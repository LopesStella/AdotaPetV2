import os

import grpc
from sqlalchemy import select

from common.logging_config import request_id_var, setup_logging

logger = setup_logging("ms-adocao")

from common.db import wait_for_database  # noqa: E402
from common.grpc_client import create_channel  # noqa: E402
from common.grpc_server import run_server  # noqa: E402
from common.resilience import (  # noqa: E402
    CircuitBreaker,
    CircuitOpenError,
    call_with_resilience,
)
from microsservicos.adocao.database import Base, SessionLocal, engine  # noqa: E402
from microsservicos.adocao.models import Adoption  # noqa: E402
from proto import animais_pb2, animais_pb2_grpc  # noqa: E402
from proto import adocao_pb2, adocao_pb2_grpc  # noqa: E402


# Local: localhost:50051 | Cloud Run: https://animais-xxxx.a.run.app
ANIMAL_SERVICE_ADDRESS = os.getenv("ANIMAIS_SERVICE_ADDR", "localhost:50051")

VALID_STATUSES = {"pendente", "aprovada", "rejeitada"}

# Folga (s) reservada para responder ao Gateway antes do prazo dele acabar.
DEADLINE_MARGIN = float(os.getenv("DEADLINE_MARGIN", "0.7"))


def abort_dependency(context, message):
    """Falha causada pelo serviço de Animais (dependência), não por este.

    O header de trailer avisa o Gateway para NÃO repetir a chamada nem abrir
    o circuito do serviço de Adoções, que está saudável.
    """
    context.set_trailing_metadata((("x-upstream-failure", "animais"),))
    context.abort(grpc.StatusCode.UNAVAILABLE, message)


def to_proto(adoption):
    return adocao_pb2.Adoption(
        id=adoption.id,
        animal_id=adoption.animal_id,
        adopter_name=adoption.adopter_name,
        adopter_email=adoption.adopter_email,
        status=adoption.status,
        created_at=adoption.created_at.isoformat(),
    )


class AdocaoService(adocao_pb2_grpc.AdocaoServiceServicer):

    def __init__(self):
        self.animal_channel = create_channel(ANIMAL_SERVICE_ADDRESS)
        self.animal_breaker = CircuitBreaker("animais")

        self.animal_client = (
            animais_pb2_grpc.AnimalServiceStub(self.animal_channel)
        )

    def _call_animais(self, operation, fn, context=None):
        """Chama o serviço de Animais com retry + circuit breaker.

        GetAnimal, ReserveAnimal e ReleaseAnimal são idempotentes
        (repetir a mesma reserva para a mesma adoção não tem efeito extra),
        por isso podem ser repetidas com segurança.
        """
        rid = request_id_var.get()

        # Propagação de deadline: as tentativas usam só o tempo que ainda
        # resta da requisição do Gateway (com folga para responder a ele).
        budget = None
        remaining = context.time_remaining() if context is not None else None
        if remaining is not None:
            budget = remaining - DEADLINE_MARGIN

        return call_with_resilience(
            fn,
            service="animais",
            operation=operation,
            breaker=self.animal_breaker,
            idempotent=True,
            metadata=(("x-request-id", rid),) if rid else None,
            time_budget=budget,
        )

    def CreateAdoption(self, request, context):
        animal_id = request.animal_id.strip()
        adopter_name = request.adopter_name.strip()
        adopter_email = request.adopter_email.strip().lower()

        if not animal_id or not adopter_name or not adopter_email:
            context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                "Animal, nome e e-mail são obrigatórios.",
            )

        if "@" not in adopter_email or "." not in adopter_email.split("@")[-1]:
            context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                "O e-mail informado é inválido.",
            )

        try:
            response = self._call_animais(
                "GetAnimal",
                lambda **kw: self.animal_client.GetAnimal(
                    animais_pb2.GetAnimalRequest(id=animal_id), **kw
                ),
                context,
            )

        except CircuitOpenError:
            abort_dependency(
                context,
                "Microsserviço de Animais indisponível no momento "
                "(circuit breaker aberto). Tente novamente em instantes.",
            )

        except grpc.RpcError as exc:
            if exc.code() == grpc.StatusCode.NOT_FOUND:
                context.abort(
                    grpc.StatusCode.NOT_FOUND,
                    "Animal não encontrado.",
                )

            abort_dependency(
                context,
                "Microsserviço de Animais indisponível. "
                "Não foi possível validar o animal.",
            )

        if not response.animal.available:
            context.abort(
                grpc.StatusCode.FAILED_PRECONDITION,
                "Este animal não está disponível para adoção.",
            )

        with SessionLocal() as db:
            adoption = Adoption(
                animal_id=animal_id,
                adopter_name=adopter_name,
                adopter_email=adopter_email,
                status="pendente",
            )

            db.add(adoption)
            db.commit()
            db.refresh(adoption)

            return adocao_pb2.AdoptionResponse(
                adoption=to_proto(adoption)
            )

    def GetAdoption(self, request, context):
        with SessionLocal() as db:
            adoption = db.get(Adoption, request.id)

            if adoption is None:
                context.abort(
                    grpc.StatusCode.NOT_FOUND,
                    "Solicitação de adoção não encontrada.",
                )

            return adocao_pb2.AdoptionResponse(
                adoption=to_proto(adoption)
            )

    def ListAdoptions(self, request, context):
        with SessionLocal() as db:
            query = select(Adoption).order_by(
                Adoption.created_at.desc()
            )

            if request.status_filter:
                if request.status_filter not in VALID_STATUSES:
                    context.abort(
                        grpc.StatusCode.INVALID_ARGUMENT,
                        "Filtro de status inválido.",
                    )

                query = query.where(
                    Adoption.status == request.status_filter
                )

            adoptions = db.scalars(query).all()

            return adocao_pb2.ListAdoptionsResponse(
                adoptions=[to_proto(a) for a in adoptions]
            )

    def UpdateAdoptionStatus(self, request, context):
        new_status = request.status.strip().lower()

        if new_status not in VALID_STATUSES:
            context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                "Status deve ser pendente, aprovada ou rejeitada.",
            )

        with SessionLocal() as db:
            # Bloqueia a solicitação durante a atualização.
            adoption = db.scalar(
                select(Adoption)
                .where(Adoption.id == request.id)
                .with_for_update()
            )

            if adoption is None:
                context.abort(
                    grpc.StatusCode.NOT_FOUND,
                    "Solicitação de adoção não encontrada.",
                )

            # Repetir a mesma atualização não causa efeitos adicionais.
            if adoption.status == new_status:
                return adocao_pb2.AdoptionResponse(
                    adoption=to_proto(adoption)
                )

            # Somente solicitações pendentes podem ser finalizadas.
            if adoption.status != "pendente":
                context.abort(
                    grpc.StatusCode.FAILED_PRECONDITION,
                    "Uma adoção finalizada não pode mudar de status.",
                )

            if new_status == "pendente":
                context.abort(
                    grpc.StatusCode.FAILED_PRECONDITION,
                    "A solicitação já está pendente.",
                )

            # Rejeitar não altera a disponibilidade do animal.
            if new_status == "rejeitada":
                adoption.status = "rejeitada"

                db.commit()
                db.refresh(adoption)

                return adocao_pb2.AdoptionResponse(
                    adoption=to_proto(adoption)
                )

            # Aprovação: solicita a reserva via gRPC.
            try:
                reservation = self._call_animais(
                    "ReserveAnimal",
                    lambda **kw: self.animal_client.ReserveAnimal(
                        animais_pb2.ReserveAnimalRequest(
                            animal_id=adoption.animal_id,
                            adoption_id=adoption.id,
                        ),
                        **kw,
                    ),
                    context,
                )

            except CircuitOpenError:
                abort_dependency(
                    context,
                    "Microsserviço de Animais indisponível no momento. "
                    "A adoção continua pendente; tente aprovar novamente.",
                )

            except grpc.RpcError as exc:
                if exc.code() == grpc.StatusCode.NOT_FOUND:
                    context.abort(
                        grpc.StatusCode.NOT_FOUND,
                        "Animal não encontrado.",
                    )

                if exc.code() == grpc.StatusCode.FAILED_PRECONDITION:
                    context.abort(
                        grpc.StatusCode.FAILED_PRECONDITION,
                        "Este animal já está indisponível ou foi adotado.",
                    )

                if exc.code() == grpc.StatusCode.INVALID_ARGUMENT:
                    context.abort(
                        grpc.StatusCode.INVALID_ARGUMENT,
                        "Dados da reserva inválidos.",
                    )

                abort_dependency(
                    context,
                    "Não foi possível confirmar a reserva do animal: "
                    "Microsserviço de Animais indisponível. "
                    "A adoção continua pendente.",
                )

            # Reserva realizada: grava a aprovação.
            try:
                adoption.status = "aprovada"
                db.commit()

            except Exception:
                db.rollback()

                # Tenta desfazer uma reserva recém-criada
                # caso a gravação da adoção falhe.
                if reservation.newly_reserved:
                    try:
                        self._call_animais(
                            "ReleaseAnimal",
                            lambda **kw: self.animal_client.ReleaseAnimal(
                                animais_pb2.ReleaseAnimalRequest(
                                    animal_id=adoption.animal_id,
                                    adoption_id=adoption.id,
                                ),
                                **kw,
                            ),
                            context,
                        )

                    except (grpc.RpcError, CircuitOpenError):
                        logger.error(
                            "Compensação falhou: reserva do animal %s "
                            "mantida para reconciliação",
                            adoption.animal_id,
                            extra={"event": "compensation_failed"},
                        )
                        # A reserva mantém o adoption_id para
                        # permitir reconciliação posterior.
                        pass

                context.abort(
                    grpc.StatusCode.INTERNAL,
                    "Falha ao salvar a aprovação da adoção.",
                )

            db.refresh(adoption)

            return adocao_pb2.AdoptionResponse(
                adoption=to_proto(adoption)
            )


def serve():
    wait_for_database(engine)
    Base.metadata.create_all(bind=engine)

    run_server(
        "adocao",
        lambda server: adocao_pb2_grpc.add_AdocaoServiceServicer_to_server(
            AdocaoService(), server
        ),
        default_port=50052,
    )


if __name__ == "__main__":
    serve()
