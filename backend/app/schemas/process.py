"""Pydantic-схемы бизнес-процессов.

Literal-типы (leg/kind/shape/fragment.kind) — чтобы генерат типов фронта вышел
строгим, а не патчился руками (CLAUDE.md). Раскладку диаграммы (координаты, активации,
изломы) НЕ персистим — она выводится на фронте из order/kind.
"""

import uuid
from typing import Literal

from pydantic import BaseModel, field_validator

from app.domain_types import FragmentKind, MessageKind, MessageLeg, NodeShape
from app.schemas.node import NodeStatus
from app.schemas.node_doc import NodeDocKind

Leg = MessageLeg
Kind = MessageKind
# Чем именно сломан шаг (см. MessageOut.invalid_reason). edge_deleted ответы больше
# не дают: значение осталось ради снимков версий, снятых до 2026-12, — они хранят
# detail шага и обязаны читаться.
MessageInvalidReason = Literal["not_chosen", "no_edge", "leg_gone", "edge_deleted"]


# ── Процесс ───────────────────────────────────────────────────────────────────
class ProcessCreate(BaseModel):
    name: str
    scope_node_id: uuid.UUID | None = None


class ProcessUpdate(BaseModel):
    # Оба опциональны; в роутере применяются через exclude_unset (null = корень схемы —
    # валидное значение, поэтому различаем «не передано» и «передано null»).
    name: str | None = None
    scope_node_id: uuid.UUID | None = None

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, v: str | None) -> str:
        # Переименование из рейла: явный null дал бы 500 на NOT NULL, пустая строка —
        # безымянный процесс. Пробелы по краям срезаем.
        name = (v or "").strip()
        if not name:
            raise ValueError("Имя процесса не может быть пустым")
        return name


class ProcessListItem(BaseModel):
    id: uuid.UUID
    name: str
    scope_node_id: uuid.UUID | None
    scope_name: str | None
    message_count: int
    # Различные статусы узлов-участников (для производного бейджа процесса в списке:
    # to-be / вывод / миграция). Пусто/только existing → бейджа нет.
    statuses: list[NodeStatus]


class ParticipantOut(BaseModel):
    """Линия жизни процесса. НЕПРИВЯЗАННЫЙ участник (node_id = null) узла в схеме не
    имеет: имя у него своё, а свойства узла (роль/форма/статус) взять неоткуда —
    поэтому все они nullable. Фронт по node_id == null рисует «сломанный» стиль, как у
    повисшей стрелки."""

    id: uuid.UUID
    node_id: uuid.UUID | None
    name: str  # живое имя узла, а у непривязанного — своё (из импорта / до удаления узла)
    role: str | None
    shape: NodeShape | None
    is_external: bool | None
    status: NodeStatus | None  # статус узла-участника (цвет плеча/линии жизни)
    order: int


class MessageOut(BaseModel):
    id: uuid.UUID
    order: int
    edge_id: uuid.UUID | None
    leg: Leg
    kind: Kind
    caption: str | None  # caption ?? default (из edge.label + плеча)
    technology: str | None  # технология канала (для tech-chip); null у повисшего
    # Концы — УЧАСТНИКИ процесса, не узлы: у непривязанного участника узла нет.
    # Граница слоёв: C4 (каналы/плечи/направления) говорит узлами, процесс — участниками.
    from_participant_id: uuid.UUID
    to_participant_id: uuid.UUID
    # Шаг опирается на СУЩЕСТВУЮЩЕЕ плечо канала. Ломается двумя способами (связи у
    # шага нет либо у связи нет плеча), и их обязательно различать: «Восстановить
    # связи» умеет чинить только первый.
    valid: bool
    # Почему шаг сломан (null — цел). Причина пустой связи считается по схеме СЕЙЧАС:
    # откуда взялась пустота (связь удалили или её не подобрал ввоз), после ON DELETE
    # SET NULL уже не узнать, а что делать человеку, видно по кандидатам:
    #   not_chosen   — связи у шага нет, а подходящие есть: выбрать (при единственной
    #                  её подхватит и «Восстановить связи»);
    #   no_edge      — связи у шага нет и подходящих нет: достроить схему или убрать шаг;
    #   leg_gone     — связь на месте, но плеча больше нет: канал сменил синхронность
    #                  на асинхронную, а у такого «ответа» не бывает;
    #   edge_deleted — только в снимках версий до 2026-12 (прежнее имя пустой связи).
    invalid_reason: MessageInvalidReason | None = None
    # Сколько связей схемы подходит шагу сейчас — по тому же правилу, что автоподбор
    # (плечо в эту сторону, концы сходятся на участников шага с учётом вложенных).
    # Больше одной — связь выбрана человеком или агентом, и выгрузка пишет перед
    # шагом «%% archmap-edge:», чтобы выбор пережил перезапись процесса текстом.
    edge_candidates: int = 0
    # Связь под шагом словами (null — связи нет): пути её концов в схеме и подпись.
    # Пути — концы СВЯЗИ (источник → цель, как нарисовано), а не шага: у ответа
    # шаг идёт обратно. Нужны карточке шага и адресу «%% archmap-edge:».
    edge_source_path: str | None = None
    edge_target_path: str | None = None
    edge_label: str | None = None
    # Схема логики, к которой привязан шаг (null — не привязан). Витрине нужен ещё и
    # узел схемы, чтобы открыть оверлей и подписать строку, — он отдаётся рядом.
    doc_id: uuid.UUID | None = None
    doc_node_id: uuid.UUID | None = None
    doc_name: str | None = None
    # Полный путь узла схемы («Ярмарка / Заказы»): карточка подписывает им строку
    # привязки, а экспорт mermaid строит адрес кругового прогона
    # «%% archmap-doc: путь / имя» (Ф7, docs/plan-process-docs-step4.md).
    doc_node_path: str | None = None
    # Синхронность канала под шагом (null — канала нет: самосообщение или повисший).
    # Нужна карточке шага: тумблер синхронности живёт там, потому что состав плеч —
    # вопрос процесса, а не C4-схемы (решение пользователя 2026-08-11). Выводить её
    # на фронте из kind можно, но окольно: связь «kind=return + leg_gone → канал
    # асинхронный» держалась бы на честном слове.
    edge_synchronous: bool | None = None
    # Версия для optimistic CAS (Д9): клиент шлёт её обратно как base_version в PATCH.
    version: int = 1


class DocChoiceOut(BaseModel):
    """Строка каталога «чем задокументирован шаг»."""

    id: uuid.UUID
    node_id: uuid.UUID
    # Путь узла человеку («Ярмарка / orders»): в каталоге бывают схемы РАЗНЫХ узлов
    # (оба участника плюс их потомки), и одного имени схемы для выбора мало.
    node_path: str
    name: str
    kind: NodeDocKind
    operation: str | None
    # Заглушка разведки (тело пустое) — её видно и здесь: привязать шаг к неописанной
    # операции законно, но человек должен понимать, что документации там пока нет.
    described: bool


class MessageDocCatalog(BaseModel):
    """Каталог для окна выбора схемы у шага.

    default_node_id — ВЛАДЕЛЕЦ шага (конец ребра, несущий логику). Это подсказка для
    подстановки, а не ограничение: каталог шире владельца намеренно (см. doc_catalog).
    null — ребра нет (повисший шаг, самосообщение), дефолта не существует.
    """

    default_node_id: uuid.UUID | None
    docs: list[DocChoiceOut]


class StepEdgeOut(BaseModel):
    """Связь схемы, подходящая шагу: на неё шаг можно поставить (PATCH edge_id)."""

    edge_id: uuid.UUID
    # Пути концов связи, как она нарисована (источник → цель): у двух связей с одной
    # подписью различаются именно концы (A1 → M и A2 → M).
    source_path: str
    target_path: str
    label: str | None
    technology: str | None
    synchronous: bool


class BranchOut(BaseModel):
    """Ветвь [иначе] у alt: начинается со start_order и идёт до следующей ветви.

    Первой ветви в списке НЕТ — она начинается с from_order фрагмента, её условие
    лежит в guard самого фрагмента. Здесь ветви со второй и дальше, по возрастанию.
    """

    start_order: int
    guard: str | None


class FragmentOut(BaseModel):
    id: uuid.UUID
    kind: FragmentKind
    from_order: int
    to_order: int
    guard: str | None
    branches: list[BranchOut]


class ProcessDetail(BaseModel):
    id: uuid.UUID
    name: str
    scope_node_id: uuid.UUID | None
    scope_name: str | None
    participants: list[ParticipantOut]
    messages: list[MessageOut]
    fragments: list[FragmentOut]


# ── Участники ─────────────────────────────────────────────────────────────────
class ParticipantCreate(BaseModel):
    node_id: uuid.UUID
    order: int


class BindResult(BaseModel):
    """Итог привязки: сам участник + сколько его повисших шагов подхватило каналы.
    Числа нужны интерфейсу: молча подхватывать и молчать — значит скрывать, что часть
    шагов осталась сломанной."""

    participant: "ParticipantOut"
    attached: int  # шагов подхватило канал
    dangling: int  # осталось повисшими (канала нет либо кандидатов несколько)


class ReattachResult(BaseModel):
    """Итог подхвата каналов по процессу. attached_ids нужен откату: он отцепляет
    ровно то, что прицепила эта операция, а не всё подряд."""

    attached: int
    dangling: int
    attached_ids: list[uuid.UUID]


class ParticipantBind(BaseModel):
    """Привязка непривязанного участника к узлу схемы.

    node_id = null — снятие привязки; нужно как компенсирующая операция для undo
    (иначе привязку нельзя было бы откатить). ПЕРЕпривязка привязанного запрещена:
    сообщения участника опираются на плечи каналов ЕГО узла, и подмена узла молча
    сделала бы их бессмысленными.
    """

    node_id: uuid.UUID | None


class ReorderPayload(BaseModel):
    ids: list[uuid.UUID]


# ── Сообщения ─────────────────────────────────────────────────────────────────
class MessageCreate(BaseModel):
    # edge_id опционален: у самосообщения (from==to, внутренняя операция) связи C4 нет.
    edge_id: uuid.UUID | None = None
    leg: Leg
    from_participant_id: uuid.UUID
    to_participant_id: uuid.UUID
    caption: str | None = None
    order: int
    # Привязка к схеме логики — «чем шаг задокументирован». Опциональна: большинство
    # шагов приезжает непривязанными, и это законное состояние (его показывает алерт
    # полноты, а не отказ ручки).
    doc_id: uuid.UUID | None = None


class MessageUpdate(BaseModel):
    caption: str | None = None
    order: int | None = None
    # Привязка к схеме логики. null — валидное значение «отвязать», поэтому ручка
    # различает «не передано» и «передан null» через exclude_unset, как у operation
    # схемы логики. Ссылочное поле: ручка проверяет, что схема из ЭТОГО проекта.
    doc_id: uuid.UUID | None = None
    # Связь под шагом — выбор из подходящих (GET …/messages/{id}/edges), когда их
    # несколько. Ссылочное поле: связь из ЭТОГО проекта и подходит шагу (плечо в его
    # сторону, концы сходятся на его участников). null — снять, нужно откату.
    edge_id: uuid.UUID | None = None
    # CAS (Д9): устаревшая версия → 409, правка от старого шага не затирает чужую.
    # None — компенсация undo без проверки (паттерн update_node / update_doc).
    base_version: int | None = None


# ── Фрагменты ─────────────────────────────────────────────────────────────────
class BranchIn(BaseModel):
    start_order: int
    guard: str | None = None


class FragmentCreate(BaseModel):
    kind: FragmentKind
    from_order: int
    to_order: int
    guard: str | None = None
    branches: list[BranchIn] = []


class FragmentUpdate(BaseModel):
    kind: FragmentKind | None = None
    from_order: int | None = None
    to_order: int | None = None
    guard: str | None = None
    # Ветви правятся ЦЕЛИКОМ (как и порядок сообщений): пришёл список — он и станет
    # новым набором; не пришёл — ветви не трогаем.
    branches: list[BranchIn] | None = None


# ── Композитор: каналы между парой участников ─────────────────────────────────
class LegOut(BaseModel):
    leg: Leg
    kind: Kind
    from_id: uuid.UUID  # СПРОЕЦИРОВАННЫЙ участник (node_id), не сырой конец ребра
    to_id: uuid.UUID
    default_caption: str | None


class ChannelOut(BaseModel):
    edge_id: uuid.UUID
    source_id: uuid.UUID
    target_id: uuid.UUID
    technology: str | None
    label: str | None
    synchronous: bool
    legs: list[LegOut]


class DirectionOut(BaseModel):
    """Куда можно завести сообщение: пара участников с плечом в эту сторону."""

    from_id: uuid.UUID
    to_id: uuid.UUID
