"""Доменное ядро бизнес-процессов: канал → плечи, проекция концов, сериализация.

Связь C4 (Edge) — не одна стрелка, а «канал с плечами»: синхронный канал отдаёт
два плеча (вызов forward + ответ return), асинхронный — одно (forward, рисуется как
событие). Синхронность задаётся явно тумблером в UI связи (Edge.is_synchronous;
дефолт — синхронный). Это «запертый
слой» из ТЗ §0: сообщение процесса может ссылаться только на легальное плечо
существующего канала, концы которого проецируются на участников процесса.

Здесь же — доменные строители ответа (сборка ProcessDetail, сериализация
участников/сообщений, стиль стрелки) и запросы (карта узлов проекта, множество
узлов области), которые раньше жили прямо в HTTP-слое routers/processes.py.
HTTP-слой лишь валидирует вход, зовёт домен и отдаёт response_model.
"""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.domain_types import FragmentKind, MessageKind, MessageLeg
from app.models.business_process import BusinessProcess
from app.models.edge import Edge
from app.models.node import Node
from app.models.node_doc import NodeDoc
from app.models.process_fragment import ProcessFragment
from app.models.process_message import ProcessMessage
from app.models.process_participant import ProcessParticipant
from app.schemas.process import (
    BranchIn,
    BranchOut,
    ChannelOut,
    FragmentOut,
    LegOut,
    MessageCreate,
    MessageInvalidReason,
    MessageOut,
    ParticipantOut,
    ProcessDetail,
    ProcessListItem,
    StepEdgeOut,
)
from app.tree import ancestors, subtree_ids


def edge_is_synchronous(edge: Edge) -> bool:
    """Синхронен ли канал. Задаётся явно тумблером в UI связи (Edge.is_synchronous).
    Авто-определения по технологии больше нет: оно зависело от текста, что неочевидно.
    Дефолт для связей без явного значения (null, в т.ч. легаси) — синхронный."""
    return edge.is_synchronous if edge.is_synchronous is not None else True


@dataclass(frozen=True)
class Leg:
    """Плечо канала. kind — производное для рендера (forward/return/async)."""

    leg: MessageLeg  # что хранится на сообщении
    kind: MessageKind  # стиль стрелки (самосообщение каналом не бывает)
    from_id: uuid.UUID  # сырой конец-источник (узел C4)
    to_id: uuid.UUID  # сырой конец-цель (узел C4)
    default_caption: str | None  # подпись по умолчанию


def legs_for_edge(edge: Edge) -> list[Leg]:
    """Набор плеч канала: forward всегда; return — только для синхронного."""
    sync = edge_is_synchronous(edge)
    legs = [
        Leg(
            leg="forward",
            kind="forward" if sync else "async",
            from_id=edge.source_id,
            to_id=edge.target_id,
            default_caption=edge.label,
        )
    ]
    if sync:
        legs.append(
            Leg(
                leg="return",
                kind="return",
                from_id=edge.target_id,
                to_id=edge.source_id,
                default_caption="ответ",
            )
        )
    return legs


def resolve_to_participant(
    node_id: uuid.UUID,
    participant_ids: set[uuid.UUID],
    all_nodes: dict[uuid.UUID, Node],
) -> uuid.UUID | None:
    """Ближайший участник, покрывающий конец ребра: сам узел или ближайший
    предок-участник (самый глубокий). None — конец не покрыт ни одним участником.

    Покрывает и прямые, и сквозные связи (конец вглубь чужого поддерева проецируется
    на предка-участника).
    """
    if node_id in participant_ids:
        return node_id
    # ancestors() даёт корень→родитель; реверс → идём от ближайшего предка вверх,
    # берём первого участника (самый глубокий побеждает).
    # Элемент архитектуры не нужен: цепочка в ответ не уходит, здесь только id.
    for a in reversed(ancestors(all_nodes, node_id, elements=None)):
        if a.id in participant_ids:
            return a.id
    return None


def legal_directions(
    edges: list[Edge],
    participant_ids: set[uuid.UUID],
    all_nodes: dict[uuid.UUID, Node],
) -> set[tuple[uuid.UUID, uuid.UUID]]:
    """Пары участников (откуда, куда), между которыми есть ПЛЕЧО канала.

    Ровно то, что композитор потом покажет списком, но сразу для всей схемы: одним
    проходом по рёбрам, тем же резолвом проекции. Нужно индикации в композиторе —
    подсветить при протягивании, куда сообщение завести можно, а куда нет.

    Направление здесь и есть ответ на вопрос про асинхронность: у асинхронного
    канала ответного плеча не существует (legs_for_edge), поэтому обратная сторона
    в набор просто не попадёт — отдельной проверки не нужно.
    """
    return {(f, t) for f, t, _leg in channel_index(edges, participant_ids, all_nodes)}


# Ключ подбора связи шагу: (узел отправителя, узел получателя, плечо).
StepKey = tuple[uuid.UUID, uuid.UUID, MessageLeg]


def channel_index(
    edges: Iterable[Edge],
    participant_ids: set[uuid.UUID],
    all_nodes: dict[uuid.UUID, Node],
) -> dict[StepKey, list[Edge]]:
    """Связи схемы по шагам, которые на них встают: (откуда, куда, плечо) → связи, чьё
    плечо проецируется ровно на эту пару участников (с учётом вложенных объектов).

    ЕДИНСТВЕННОЕ правило подбора связи шагу. По нему ввоз из текста ставит шаг на
    связь, «Восстановить связи» подхватывает повисшие, шаг получает причину пустой
    связи и список связей на выбор, а правка проверяет выбранную. Сам шаг встаёт
    только на единственную подходящую: из нескольких (между парой бывают и REST, и
    Kafka, и связи двух компонентов одного контейнера) выбирает человек или агент.

    Один проход по связям на процесс вместо прохода на каждый шаг; проекция конца
    запоминается — у связей общие концы, а обход предков на каждый конец заново
    стоил бы глубину дерева на связь.
    """
    if not participant_ids:
        return {}
    seen: dict[uuid.UUID, uuid.UUID | None] = {}

    def project(node_id: uuid.UUID) -> uuid.UUID | None:
        if node_id not in seen:
            seen[node_id] = resolve_to_participant(node_id, participant_ids, all_nodes)
        return seen[node_id]

    out: dict[StepKey, list[Edge]] = {}
    for edge in edges:
        for leg in legs_for_edge(edge):
            f = project(leg.from_id)
            t = project(leg.to_id)
            if f is not None and t is not None and f != t:
                out.setdefault((f, t, leg.leg), []).append(edge)
    return out


def step_candidates(
    msg: ProcessMessage,
    part_by_id: dict[uuid.UUID, ProcessParticipant],
    index: dict[StepKey, list[Edge]],
) -> list[Edge]:
    """Связи, на которые может встать шаг. Пусто у самосообщения (у внутренней
    операции связи C4 нет) и у шага с непривязанным концом (у участника без объекта
    связей нет)."""
    if msg.from_participant_id == msg.to_participant_id:
        return []
    frm = part_by_id.get(msg.from_participant_id)
    to = part_by_id.get(msg.to_participant_id)
    if frm is None or to is None or frm.node_id is None or to.node_id is None:
        return []
    return index.get((frm.node_id, to.node_id, msg.leg), [])


def project_edges(db: Session, project_id: uuid.UUID) -> list[Edge]:
    """Все связи проекта — материал channel_index."""
    return db.query(Edge).filter(Edge.project_id == project_id).all()


def process_list_items(
    db: Session,
    project_id: uuid.UUID,
    all_nodes: dict[uuid.UUID, Node],
    only_ids: set[uuid.UUID] | None = None,
) -> list[ProcessListItem]:
    """Список процессов проекта с счётчиком сообщений и статусами участников.

    Общий строитель для GET /processes (only_ids=None — все процессы проекта) и
    GET /nodes/{id}/processes (only_ids — процессы с участием узла/поддерева).
    Сортировка — по дате создания (стабильный порядок списка).
    """
    if only_ids is not None and not only_ids:
        return []
    proc_filter = [BusinessProcess.project_id == project_id]
    if only_ids is not None:
        proc_filter.append(BusinessProcess.id.in_(only_ids))
    # Счётчик сообщений только по отобранным процессам (join к BusinessProcess).
    # Comprehension с распаковкой строк: dict(Row...) не типизируется (Row не
    # подтип tuple для mypy), а {pid: cnt for ...} выводится чисто.
    counts: dict[uuid.UUID, int] = {
        pid: cnt
        for pid, cnt in (
            db.query(ProcessMessage.process_id, func.count(ProcessMessage.id))
            .join(BusinessProcess, BusinessProcess.id == ProcessMessage.process_id)
            .filter(*proc_filter)
            .group_by(ProcessMessage.process_id)
            .all()
        )
    }
    # Статусы узлов-участников по процессам — для производного бейджа в списке.
    proc_statuses: dict[uuid.UUID, set[str]] = {}
    for proc_id, node_id in (
        db.query(ProcessParticipant.process_id, ProcessParticipant.node_id)
        .join(BusinessProcess, BusinessProcess.id == ProcessParticipant.process_id)
        .filter(*proc_filter)
        .all()
    ):
        node = all_nodes.get(node_id)
        if node is not None:
            proc_statuses.setdefault(proc_id, set()).add(node.status)
    out: list[ProcessListItem] = []
    for proc in (
        db.query(BusinessProcess).filter(*proc_filter).order_by(BusinessProcess.created_at).all()
    ):
        scope = all_nodes.get(proc.scope_node_id) if proc.scope_node_id else None
        out.append(
            ProcessListItem(
                id=proc.id,
                name=proc.name,
                scope_node_id=proc.scope_node_id,
                scope_name=scope.name if scope else None,
                message_count=counts.get(proc.id, 0),
                statuses=sorted(proc_statuses.get(proc.id, set())),
            )
        )
    return out


# ── Запросы и сериализация (питали HTTP-слой routers/processes.py) ────────────
def load_nodes(db: Session, project_id: uuid.UUID) -> dict[uuid.UUID, Node]:
    """Карта узлов проекта — для проекции концов и проверки области."""
    return {n.id: n for n in db.query(Node).filter(Node.project_id == project_id).all()}


def scope_node_ids(
    all_nodes: dict[uuid.UUID, Node], scope_node_id: uuid.UUID | None
) -> set[uuid.UUID]:
    """Множество узлов, из которых можно брать участников: поддерево scope или вся схема."""
    if scope_node_id is None:
        return set(all_nodes.keys())
    return subtree_ids(all_nodes, scope_node_id)


def _message_kind(leg: MessageLeg, edge: Edge | None) -> MessageKind:
    """Стиль стрелки: return → return; forward на async-канале → async; иначе forward."""
    if leg == "return":
        return "return"
    if edge is not None and not edge_is_synchronous(edge):
        return "async"
    return "forward"


def default_caption(leg: MessageLeg, edge: Edge | None) -> str | None:
    """Подпись, которую канал даёт плечу: метка связи у вызова, «ответ» у ответа.

    Точка применения ОДНА — создание шага (create_message замораживает это значение
    в собственную подпись). При чтении подпись больше не выводится: см. message_out.
    """
    if leg == "return":
        return "ответ"
    return edge.label if edge is not None else None


def participant_out(p: ProcessParticipant, node: Node | None) -> ParticipantOut:
    """Сериализация участника процесса (линия жизни).

    Узла может не быть — участник непривязан (имя не сопоставили при импорте) или
    осиротел (узел удалили, FK погасил ссылку). Тогда имя берём у самого участника,
    а свойств узла нет вовсе — их неоткуда взять, и придумывать нельзя: «сервис
    existing» по умолчанию выглядел бы как настоящий узел.
    """
    if node is None:
        return ParticipantOut(
            id=p.id, node_id=None, name=p.name,
            role=None, shape=None, is_external=None, status=None, order=p.order,
        )
    return ParticipantOut(
        id=p.id,
        node_id=p.node_id,
        name=node.name,
        role=node.role,
        shape=node.shape,
        is_external=node.is_external,
        status=node.status,
        order=p.order,
    )


def participant_node(p: ProcessParticipant, all_nodes: dict[uuid.UUID, Node]) -> Node | None:
    """Узел участника, если он есть и жив. Единая точка — иначе индексация
    all_nodes[p.node_id] падала бы на непривязанных."""
    return all_nodes.get(p.node_id) if p.node_id else None


def bound_node_ids(participants: Iterable[ProcessParticipant]) -> set[uuid.UUID]:
    """Узлы участников для проекции концов связи. Непривязанные исключены: плечо
    канала на них не приземляется — у них нет узла, к которому канал мог бы вести."""
    return {p.node_id for p in participants if p.node_id is not None}


def node_path(all_nodes: dict[uuid.UUID, Node], node_id: uuid.UUID) -> str:
    """Полный путь узла от корня («Ярмарка / Заказы») — подпись каталога и карточки,
    он же адресная часть кругового прогона «%% archmap-doc: путь / имя» (Ф7)."""
    node = all_nodes[node_id]
    # Элемент архитектуры не нужен: из цепочки берутся только имена.
    chain = ancestors(all_nodes, node.id, elements=None)
    return " / ".join([*(a.name for a in chain), node.name])


def message_out(
    msg: ProcessMessage,
    edge: Edge | None,
    part_by_id: dict[uuid.UUID, ProcessParticipant],
    doc_by_id: dict[uuid.UUID, NodeDoc],
    all_nodes: dict[uuid.UUID, Node],
    candidates: Sequence[Edge],
) -> MessageOut:
    """Сериализация сообщения процесса.

    ПОДПИСЬ У ШАГА ВСЕГДА СВОЯ (решение пользователя 2026-08-11): отдаём ровно то,
    что лежит в строке, и ничего не выводим из канала. Прежде пустая подпись значила
    «показывать то, что даёт канал», и два неотличимых на вид шага вели себя
    по-разному — ради чего всё и менялось. Дефолт канала теперь ЗАМОРАЖИВАЕТСЯ ОДИН
    РАЗ, при создании шага (create_message), и дальше живёт как обычный текст.
    Цена решения принята сознательно: переименование связи в схеме до процессов
    больше не доезжает — подписи правятся руками.

    Самосообщение (внутренняя операция участника): концы совпадают, связи C4 нет.
    kind="self", valid всегда true (это не повисшая связь — её тут и не было).

    doc_by_id — схемы логики, на которые ссылаются шаги, загруженные ОДНИМ запросом.
    Параметр обязателен намеренно: с дефолтом «пусто» забытый вызов молча отдавал бы
    шаги без привязки, а витрина показала бы их непривязанными — тихая потеря данных.
    Пустой словарь законен (в наборе нет ни одной привязки), отсутствующий id — тоже:
    ON DELETE SET NULL уже обнулил бы ссылку, поэтому промах карты означает лишь, что
    вызывающий не грузил схемы, и шаг честно едет непривязанным.

    candidates — подходящие шагу связи (step_candidates). Обязательны по той же
    причине: по ним шаг без связи узнаёт, выбрать её или достроить схему, а выгрузка —
    писать ли «%% archmap-edge:». Забытый вызов молча врал бы «связи нет».
    """
    is_self = msg.from_participant_id == msg.to_participant_id
    caption = msg.caption
    invalid_reason: MessageInvalidReason | None = None
    if is_self:
        kind = "self"
        valid = True
    else:
        kind = _message_kind(msg.leg, edge)
        if msg.edge_id is None or edge is None:
            # Подходящие связи есть — связь не выбрана (их несколько, либо схему
            # достроили после ввоза); нет ни одной — схеме не хватает связи.
            invalid_reason = "not_chosen" if candidates else "no_edge"
        elif msg.leg == "return" and not edge_is_synchronous(edge):
            # Канал сменил синхронность уже ПОСЛЕ создания шага: плеча «ответ» у
            # асинхронного канала нет (legs_for_edge), и create_message такое
            # отклоняет — но существующий шаг переживал смену молча и продолжал
            # считаться корректным. Связь при этом на месте, поэтому причина
            # отдельная: «Восстановить связи» тут бессильна (она чинит только
            # edge_id IS NULL), лечится возвратом синхронности или удалением шага.
            invalid_reason = "leg_gone"
        valid = invalid_reason is None
    # Привязка: промах карты значит «вызывающий не грузил схемы» — шаг честно едет
    # непривязанным, а не падает (см. docstring).
    doc = doc_by_id.get(msg.doc_id) if msg.doc_id else None
    return MessageOut(
        id=msg.id,
        order=msg.order,
        edge_id=msg.edge_id,
        leg=msg.leg,
        kind=kind,
        caption=caption,
        technology=edge.technology if edge is not None else None,
        # Концы — УЧАСТНИКИ, а не узлы: у непривязанного узла нет, и два таких конца
        # были бы неразличимы. Граница слоёв: C4 (каналы, плечи, направления) говорит
        # узлами, слой процесса — участниками. Заодно ушла лишняя конвертация:
        # id участника лежит прямо в строке сообщения.
        from_participant_id=msg.from_participant_id,
        to_participant_id=msg.to_participant_id,
        valid=valid,
        invalid_reason=invalid_reason,
        doc_id=doc.id if doc else None,
        doc_node_id=doc.node_id if doc else None,
        doc_name=doc.name if doc else None,
        # Промах карты узлов невозможен, пока схема из этого проекта (_check_doc),
        # но .get бережёт от гонки с параллельным удалением узла.
        doc_node_path=(
            node_path(all_nodes, doc.node_id) if doc and doc.node_id in all_nodes else None
        ),
        edge_synchronous=None if edge is None else edge_is_synchronous(edge),
        edge_candidates=len(candidates),
        edge_source_path=_path_or_none(all_nodes, edge.source_id if edge else None),
        edge_target_path=_path_or_none(all_nodes, edge.target_id if edge else None),
        edge_label=edge.label if edge is not None else None,
        version=msg.version,
    )


def _path_or_none(all_nodes: dict[uuid.UUID, Node], node_id: uuid.UUID | None) -> str | None:
    """Путь конца связи; None — связи нет или узла уже нет в карте (гонка с удалением)."""
    return node_path(all_nodes, node_id) if node_id is not None and node_id in all_nodes else None


def messages_out(
    db: Session,
    proc: BusinessProcess,
    msgs: Iterable[ProcessMessage],
    all_nodes: dict[uuid.UUID, Node],
    edges: list[Edge] | None = None,
) -> list[MessageOut]:
    """Шаги процесса для ответа, по order. Связи, схемы логики и подходящие связи
    собираются один раз на вызов, а не на шаг. edges — все связи проекта, если
    вызывающий их уже загрузил (снимок версий, архив); иначе один запрос."""
    if edges is None:
        edges = project_edges(db, proc.project_id)
    edge_by_id = {e.id: e for e in edges}
    part_by_id = {p.id: p for p in proc.participants}
    index = channel_index(edges, bound_node_ids(proc.participants), all_nodes)
    ordered = sorted(msgs, key=lambda m: m.order)
    doc_by_id = docs_for_messages(db, ordered)
    return [
        message_out(
            m,
            edge_by_id.get(m.edge_id) if m.edge_id else None,
            part_by_id,
            doc_by_id,
            all_nodes,
            step_candidates(m, part_by_id, index),
        )
        for m in ordered
    ]


def step_edge_choices(
    db: Session, proc: BusinessProcess, msg: ProcessMessage, all_nodes: dict[uuid.UUID, Node]
) -> list[StepEdgeOut]:
    """Связи на выбор для шага — ровно те, что учитывает автоподбор (channel_index).
    Порядок читает человек, поэтому он устойчивый: по путям концов, подписи, технологии."""
    part_by_id = {p.id: p for p in proc.participants}
    index = channel_index(
        project_edges(db, proc.project_id), bound_node_ids(proc.participants), all_nodes
    )
    out = [
        StepEdgeOut(
            edge_id=e.id,
            source_path=node_path(all_nodes, e.source_id),
            target_path=node_path(all_nodes, e.target_id),
            label=e.label,
            technology=e.technology,
            synchronous=edge_is_synchronous(e),
        )
        for e in step_candidates(msg, part_by_id, index)
        if e.source_id in all_nodes and e.target_id in all_nodes
    ]
    out.sort(key=lambda c: (c.source_path, c.target_path, c.label or "", c.technology or ""))
    return out


def reattach_dangling(
    db: Session,
    proc: BusinessProcess,
    all_nodes: dict[uuid.UUID, Node],
    part: ProcessParticipant | None = None,
) -> tuple[int, int, list[uuid.UUID]]:
    """Подхват каналов для повисших шагов. part=None — по всему процессу.

    Возвращает (подхвачено, осталось, id подхваченных). Список нужен откату: он
    отцепляет ровно то, что прицепила эта операция.

    Зачем: пока участник был непривязан, его шаги существовать как плечи канала не
    могли — узла-то не было. После привязки канал в схеме может найтись, и шаг обязан
    перестать быть повисшим: иначе пользователь видит сломанные стрелки при живых
    каналах и починить их нечем (edge_id не патчится ни через API, ни в интерфейсе).

    Подхватываем ТОЛЬКО при единственном кандидате (channel_index). Между парой узлов
    бывает несколько каналов (REST и Kafka), и выбирать за пользователя нельзя — такой
    шаг остаётся повисшим и попадает в отчёт числом; связь ему выбирают правкой шага.
    Шаг, которому связь уже выбрали, не трогаем: подхват видит только пустые.
    """
    part_by_id = {p.id: p for p in proc.participants}
    index = channel_index(
        project_edges(db, proc.project_id), bound_node_ids(proc.participants), all_nodes
    )
    attached: list[uuid.UUID] = []
    left = 0
    for msg in proc.messages:
        if msg.edge_id is not None:
            continue
        if msg.from_participant_id == msg.to_participant_id:
            continue  # самосообщение — канала у него и не было
        if part is not None and part.id not in (msg.from_participant_id, msg.to_participant_id):
            continue
        frm = part_by_id.get(msg.from_participant_id)
        to = part_by_id.get(msg.to_participant_id)
        if frm is None or to is None or frm.node_id is None or to.node_id is None:
            left += 1  # второй конец всё ещё непривязан — цеплять не к чему
            continue
        candidates = step_candidates(msg, part_by_id, index)
        if len(candidates) == 1:
            msg.edge_id = candidates[0].id
            attached.append(msg.id)
        else:
            left += 1
    return len(attached), left, attached


def detach_messages(proc: BusinessProcess, part: ProcessParticipant) -> int:
    """Отцепить шаги участника от каналов — компенсация подхвата при снятии привязки.
    Без неё undo оставил бы шаги привязанными к каналам узла, которого у участника уже
    нет: концы плеча перестали бы проецироваться на него."""
    detached = 0
    for msg in proc.messages:
        if msg.edge_id is None:
            continue
        if part.id in (msg.from_participant_id, msg.to_participant_id):
            msg.edge_id = None
            detached += 1
    return detached


def fragment_out(frag: ProcessFragment) -> FragmentOut:
    """Фрагмент в контракт. Ветви — по возрастанию границы (порядок держит relationship),
    первой ветви среди них нет: она начинается с from_order, её условие — в guard."""
    return FragmentOut(
        id=frag.id,
        kind=frag.kind,
        from_order=frag.from_order,
        to_order=frag.to_order,
        guard=frag.guard,
        branches=[BranchOut(start_order=b.start_order, guard=b.guard) for b in frag.branches],
    )


# Логику несёт только сервис: у базы, брокера и человека схем логики не бывает
# (фронтовый shapeDocs — logic: shape === "service"; тот же отбор у конфигурации,
# config_import.py:162).
LOGIC_SHAPE = "service"


@dataclass(frozen=True)
class DocChoice:
    """Строка каталога «чем задокументирован шаг»: схема, её узел и путь узла."""

    doc: NodeDoc
    node: Node
    path: str
    # Схема лежит в поддереве ВЛАДЕЛЬЦА шага — такие идут первыми.
    own: bool


def owner_node_id(edge: Edge | None, all_nodes: dict[uuid.UUID, Node]) -> uuid.UUID | None:
    """Чью схему логики описывает шаг — конец РЕБРА, несущий логику.

    Правило считается ОТ РЕБРА, а не от плеча: и запрос, и ответ описывает один и тот
    же исполнитель — тот, кто делает работу. Формулировка «владелец = цель канала»
    переворачивала бы концы у каждого третьего шага: у плеча return from/to меняются
    местами, а таких шагов на живых данных 52 из 156 (дефект Д1 челленджа, замер —
    docs/plan-process-docs-step3.md).

    Цель логики не несёт (база, брокер, человек) — владельцем становится источник:
    обращение к базе описывает тот, кто обращается. Замер: переключение результативно
    в 43 случаях из 43, шагов вовсе без владельца нет.

    None — ребра нет (повисший шаг или самосообщение): выводить не из чего, и человек
    выбирает схему сам.
    """
    if edge is None:
        return None
    target = all_nodes.get(edge.target_id)
    if target is not None and target.shape == LOGIC_SHAPE:
        return target.id
    source = all_nodes.get(edge.source_id)
    return source.id if source is not None and source.shape == LOGIC_SHAPE else None


def doc_catalog(
    db: Session,
    msg: ProcessMessage,
    part_by_id: dict[uuid.UUID, ProcessParticipant],
    edge: Edge | None,
    all_nodes: dict[uuid.UUID, Node],
) -> tuple[uuid.UUID | None, list[DocChoice]]:
    """(владелец, каталог схем) для шага. Владелец — только дефолт, не ограничение.

    СКОУП — поддеревья ОБОИХ участников шага, а не одного лишь владельца. Причина в
    данных: клиентский сценарий живёт у ВЫЗЫВАЮЩЕГО («Оформление заказа (checkout)» на
    веб-витрине), и шаг «витрина → orders» человек вправе задокументировать как со
    стороны исполнителя, так и со стороны клиента. Каталог, суженный до владельца,
    запирал бы этот законный ответ; порядок вместо запрета — схемы владельца первыми.

    Поддерево, а не сам узел-участник: на системной диаграмме участник обычно
    контейнер, а своих схем у контейнера быть не должно (алерт AL24) — каталог был бы
    вечно пуст (решение Р3, docs/plan-process-docs-step2.md).
    """
    scope: set[uuid.UUID] = set()
    for pid in {msg.from_participant_id, msg.to_participant_id}:
        part = part_by_id.get(pid)
        if part is not None and part.node_id is not None:
            scope |= subtree_ids(all_nodes, part.node_id)
    if not scope:
        return None, []

    owner = owner_node_id(edge, all_nodes)
    own_scope = subtree_ids(all_nodes, owner) if owner else set()
    docs = db.query(NodeDoc).filter(NodeDoc.node_id.in_(scope)).all()

    out: list[DocChoice] = []
    for d in docs:
        node = all_nodes.get(d.node_id)
        if node is None:  # схема узла вне проекта в скоуп не попадала бы
            continue
        out.append(
            DocChoice(doc=d, node=node, path=node_path(all_nodes, node.id), own=d.node_id in own_scope)
        )
    # Свои первыми, дальше по пути узла и имени схемы: порядок читает человек, и он
    # обязан быть устойчивым между запросами.
    out.sort(key=lambda c: (not c.own, c.path, c.doc.name))
    return owner, out


def docs_for_messages(
    db: Session, msgs: Iterable[ProcessMessage]
) -> dict[uuid.UUID, NodeDoc]:
    """Схемы, на которые ссылаются шаги, — ОДНИМ запросом (см. message_out).

    Лениво по одной это был бы N+1: у монолита в процессе десяток шагов. Тело схемы не
    тянем — оно отложено (NodeDoc.content), а витрине нужны только имя и узел.
    """
    ids = {m.doc_id for m in msgs if m.doc_id}
    if not ids:
        return {}
    return {d.id: d for d in db.query(NodeDoc).filter(NodeDoc.id.in_(ids)).all()}


def build_process_detail(
    db: Session,
    proc: BusinessProcess,
    all_nodes: dict[uuid.UUID, Node],
    edges: list[Edge] | None = None,
) -> ProcessDetail:
    """Полная сборка процесса: участники (по order), сообщения (по order, с плечами,
    валидностью и подходящими связями), фрагменты (по from_order). edges — все связи
    проекта, если вызывающий собирает много процессов подряд (см. messages_out)."""
    parts = sorted(proc.participants, key=lambda p: p.order)
    messages = messages_out(db, proc, proc.messages, all_nodes, edges)
    fragments = [fragment_out(f) for f in sorted(proc.fragments, key=lambda f: f.from_order)]
    scope_node = all_nodes.get(proc.scope_node_id) if proc.scope_node_id else None
    return ProcessDetail(
        id=proc.id,
        name=proc.name,
        scope_node_id=proc.scope_node_id,
        scope_name=scope_node.name if scope_node else None,
        participants=[participant_out(p, participant_node(p, all_nodes)) for p in parts],
        messages=messages,
        fragments=fragments,
    )


class ProcessRuleError(Exception):
    """Шаг или фрагмент нарушает правило процесса. status и detail — для ответа API:
    роутер переводит ошибку в HTTP один в один."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


@dataclass
class MessageDraft:
    """Проверенный шаг процесса — всё, что нужно, чтобы его записать и отдать."""

    edge: Edge | None
    sender: ProcessParticipant
    receiver: ProcessParticipant
    caption: str | None
    nodes: dict[uuid.UUID, Node]


def validate_message(
    db: Session, project_id: uuid.UUID, proc: BusinessProcess, payload: MessageCreate
) -> MessageDraft:
    """Правила нового шага (аудит Q-9: жили в роутере). Порядок проверок — часть
    контракта: при нескольких нарушениях отвечает первое."""
    # Самосообщение: внутренняя операция участника — НЕ плечо канала C4, поэтому
    # «запертый слой» к нему не применяется (концы совпадают, связи нет). Это
    # сознательное исключение из правила «сообщение = плечо существующего канала».
    if payload.from_participant_id == payload.to_participant_id:
        if payload.edge_id is not None:
            raise ProcessRuleError(422, "Сообщение самому себе не привязывается к связи")
        frm = db.get(ProcessParticipant, payload.from_participant_id)
        if frm is None or frm.process_id != proc.id:
            raise ProcessRuleError(422, "Участник не из этого процесса")
        check_step_doc(db, payload.doc_id, project_id)
        # Узлы нужны message_out для пути узла схемы (doc_node_path).
        return MessageDraft(None, frm, frm, payload.caption, load_nodes(db, project_id))
    if payload.edge_id is None:
        raise ProcessRuleError(422, "Не указана связь")
    # Непривязанный участник узла не имеет, значит и канала к нему в C4 нет — плечу
    # не на что опереться. Говорим это прямо: иначе пользователь упёрся бы в
    # «концы связи не проецируются» и гадал, что не так.
    for pid in (payload.from_participant_id, payload.to_participant_id):
        part = db.get(ProcessParticipant, pid)
        if part is not None and part.process_id == proc.id and part.node_id is None:
            raise ProcessRuleError(
                422,
                "Участник не привязан к объекту схемы, поэтому у него нет связей. "
                "Сначала привяжите его к объекту",
            )
    edge = db.get(Edge, payload.edge_id)
    if edge is None or edge.project_id != project_id:
        raise ProcessRuleError(404, "Связь не найдена")
    # 2) leg легален: return только для синхронного канала
    if payload.leg == "return" and not edge_is_synchronous(edge):
        raise ProcessRuleError(422, "Связь асинхронная, ответа по ней не бывает")
    # 3) концы — участники этого процесса
    frm = db.get(ProcessParticipant, payload.from_participant_id)
    to = db.get(ProcessParticipant, payload.to_participant_id)
    if frm is None or frm.process_id != proc.id:
        raise ProcessRuleError(422, "Отправитель не участник процесса")
    if to is None or to.process_id != proc.id:
        raise ProcessRuleError(422, "Получатель не участник процесса")
    # 4) проекция сырых концов плеча сходится именно на этих участников
    all_nodes = load_nodes(db, project_id)
    participant_ids = bound_node_ids(proc.participants)
    leg = next((leg for leg in legs_for_edge(edge) if leg.leg == payload.leg), None)
    if leg is None:
        raise ProcessRuleError(422, "Эта связь не подходит для такого сообщения")
    if (
        resolve_to_participant(leg.from_id, participant_ids, all_nodes) != frm.node_id
        or resolve_to_participant(leg.to_id, participant_ids, all_nodes) != to.node_id
    ):
        raise ProcessRuleError(422, "Концы связи не совпадают с выбранными участниками")
    check_step_doc(db, payload.doc_id, project_id)
    # Подпись у шага всегда СВОЯ: дефолт канала (метка связи у вызова, «ответ» у
    # ответа) замораживается здесь, один раз, и дальше живёт обычным текстом. Пустую
    # подпись присылает композитор — он и означает «возьми дефолт».
    caption = payload.caption if payload.caption is not None else default_caption(payload.leg, edge)
    return MessageDraft(edge, frm, to, caption, all_nodes)

def check_step_edge(
    db: Session,
    project_id: uuid.UUID,
    proc: BusinessProcess,
    msg: ProcessMessage,
    edge_id: uuid.UUID | None,
    all_nodes: dict[uuid.UUID, Node],
) -> None:
    """Связь, на которую ставят шаг правкой (выбор из нескольких подходящих). Тот же
    «запертый слой», что у нового шага: связь из ЭТОГО проекта, плечо в сторону шага,
    концы сходятся на его участников. Проверка — по тому же channel_index, по которому
    шагу предлагают связи, поэтому принимается ровно то, что было в списке.
    null — снять связь: законно, этим откатывается выбор."""
    if edge_id is None:
        return
    if msg.from_participant_id == msg.to_participant_id:
        raise ProcessRuleError(422, "Сообщение самому себе не привязывается к связи")
    edge = db.get(Edge, edge_id)
    if edge is None or edge.project_id != project_id:
        raise ProcessRuleError(404, "Связь не найдена")
    part_by_id = {p.id: p for p in proc.participants}
    for pid in (msg.from_participant_id, msg.to_participant_id):
        part = part_by_id.get(pid)
        if part is None or part.node_id is None:
            raise ProcessRuleError(
                422,
                "Участник не привязан к объекту схемы, поэтому у него нет связей. "
                "Сначала привяжите его к объекту",
            )
    if msg.leg == "return" and not edge_is_synchronous(edge):
        raise ProcessRuleError(422, "Связь асинхронная, ответа по ней не бывает")
    index = channel_index([edge], bound_node_ids(proc.participants), all_nodes)
    if edge not in step_candidates(msg, part_by_id, index):
        raise ProcessRuleError(422, "Концы связи не совпадают с участниками шага")


def check_step_doc(db: Session, doc_id: uuid.UUID | None, project_id: uuid.UUID) -> None:
    """Схема привязки обязана принадлежать ЭТОМУ проекту.

    Без проверки шаг ссылался бы на строку чужого проекта: id приходит от клиента, а
    FK на уровне БД межпроектную границу не знает — project_id у схемы не свой, он
    берётся через узел. Это и есть дефект Д6 челленджа, ради которого правка шага
    переведена на белый список полей.

    404, а не 403: чужая схема для этого проекта попросту не существует — тот же ответ,
    что и на выдуманный id, и он не подтверждает существование чужой строки.
    """
    if doc_id is None:  # «отвязать» — законное значение
        return
    ok = (
        db.query(NodeDoc.id)
        .join(Node, Node.id == NodeDoc.node_id)
        .filter(NodeDoc.id == doc_id, Node.project_id == project_id)
        .first()
    )
    if ok is None:
        raise ProcessRuleError(404, "Схема логики не найдена")


def check_fragment(
    kind: FragmentKind,
    from_order: int,
    to_order: int,
    branches: list[BranchIn],
    span_steps: int | None,
) -> None:
    """Границы фрагмента и его ветвей. Проверяется РЕЗУЛЬТАТ (после применения патча),
    а не вход: частичная правка может сломать инвариант, не упоминая нарушенного поля.

    Ветви [иначе] — только у alt (у opt/loop/par альтернативы нет), строго ВНУТРИ
    охвата (start == from_order оставил бы первую ветвь пустой, за to_order — ветвь
    вне рамки) и строго по возрастанию (две ветви с одной границей неразличимы).

    span_steps — сколько шагов накрывает охват; None означает «ветви в запросе не
    приходили, считать их нечего». Ограничение «ветвей не больше, чем шагов» держим
    ТОЛЬКО на явно присланном списке: иначе фрагмент, из-под которого удалили шаги,
    стало бы невозможно править вовсе — любой патч упирался бы в старые ветви.
    """
    if from_order > to_order:
        raise ProcessRuleError(422, "from_order должен быть ≤ to_order")
    if not branches:
        return
    if kind != "alt":
        raise ProcessRuleError(422, "Ветки «иначе» бывают только у alt")
    prev = from_order
    for b in branches:
        if not (prev < b.start_order <= to_order):
            raise ProcessRuleError(
                422,
                (
                    "Границы веток должны идти по порядку внутри фрагмента: "
                    "from_order < start_order ≤ to_order"
                ),
            )
        prev = b.start_order
    # Первая ветвь тоже занимает шаг, поэтому строк должно быть строго меньше шагов.
    if span_steps is not None and len(branches) >= span_steps:
        raise ProcessRuleError(
            422,
            "Веток больше, чем шагов во фрагменте",
        )


def channels_between(
    db: Session, project_id: uuid.UUID, proc: BusinessProcess, a: uuid.UUID, b: uuid.UUID
) -> list[ChannelOut]:
    """Каналы схемы между двумя участниками процесса (концы — узлы, на которые
    участники привязаны, с проекцией сквозных связей) и плечи каждого канала, уже
    спроецированные на участников: их фронт и пришлёт в POST /messages."""
    all_nodes = load_nodes(db, project_id)
    participant_ids = bound_node_ids(proc.participants)
    pair = {a, b}
    out: list[ChannelOut] = []
    for edge in db.query(Edge).filter(Edge.project_id == project_id).all():
        p = resolve_to_participant(edge.source_id, participant_ids, all_nodes)
        q = resolve_to_participant(edge.target_id, participant_ids, all_nodes)
        if p is None or q is None or p == q or {p, q} != pair:
            continue
        legs_out: list[LegOut] = []
        for leg in legs_for_edge(edge):
            # Концы плеча проецируем на участников — фронт пришлёт их в POST /messages
            f = resolve_to_participant(leg.from_id, participant_ids, all_nodes)
            t = resolve_to_participant(leg.to_id, participant_ids, all_nodes)
            if f is None or t is None:
                continue
            legs_out.append(
                LegOut(
                    leg=leg.leg,
                    kind=leg.kind,
                    from_id=f,
                    to_id=t,
                    default_caption=leg.default_caption,
                )
            )
        out.append(
            ChannelOut(
                edge_id=edge.id,
                source_id=edge.source_id,
                target_id=edge.target_id,
                technology=edge.technology,
                label=edge.label,
                synchronous=edge_is_synchronous(edge),
                legs=legs_out,
            )
        )
    return out
