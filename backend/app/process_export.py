"""Экспорт процесса в Mermaid sequenceDiagram (Ф2 архива, решение Р2).

ПЕРЕНОС фронтового конвертера toMermaid.ts, а не его близнец: фронт свой
конвертер удаляет и зовёт ручку — реализация ровно одна, иначе они разошлись бы
(принцип проекта, тот же, что у directions и каталога шага). Гарантия переноса —
построчное совпадение с выдачей фронтового конвертера на живых процессах,
снятой ДО удаления (полевой прогон Ф2).

Устройство повторяет оригинал: участники нумеруются по порядку (P1, P2… — в
идентификаторах Mermaid лучше избегать дефисов UUID), сообщения и фрагменты
раскладываются по индексам строк (индекс = число сообщений с меньшим order).
Привязка шага к схеме логики едет строкой «%% archmap-doc: путь узла / имя»
ПЕРЕД шагом (Ф7 эпика «процессы → доки шага»): в строку шага её не вписать —
всё после первого двоеточия mermaid читает как подпись.

Архив (и только он) передаёт ещё АДРЕСА узлов (app/node_ref.py): участник, чьё
имя в проекте не уникально, получает перед собой строку «%% archmap-node: адрес»
— по ней создание из архива привяжет его к ПРАВИЛЬНОМУ узлу, а имя, которое
видит человек, остаётся голым; привязка шага к схеме тёзки пишется адресом узла
с уточнителем. Без тёзок и одноимённых узлов вывод прежний байт-в-байт.

Связь, которую шагу выбрали из нескольких подходящих, едет строкой «%% archmap-edge:
источник → цель · подпись · технология» перед шагом (2026-12): перезапись процесса
текстом и ввоз архива сами ставят шаг только на единственную подходящую связь, и без
строки выбор пропадал бы. Шагам с единственной подходящей связью строка не нужна —
их вывод прежний байт-в-байт.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass

from app.schemas.process import MessageOut, ProcessDetail
from app.text import sequence_text

# Чистка текста реплики/условия — app.text.sequence_text: Mermaid обрывает оператор на
# переводе строки и плохо реагирует на «;».

# Прочерк вместо пустого текста: подписи шага и подписи связи в адресе.
PLACEHOLDER = "—"
# Разделители адреса связи «источник → цель · подпись · технология».
EDGE_ARROW = " → "
EDGE_SEP = " · "


def edge_address(
    source_path: str, target_path: str, label: str | None, technology: str | None
) -> str:
    """Адрес связи для «%% archmap-edge:», полный: концы, подпись (прочерк, если её
    нет) и технология, если она есть. Между одними концами связей бывает несколько
    (рабочий канал и поток ошибок), их различает подпись, а одноимённые — технология.
    Путями, а не id: так выбор переживает и ввоз архива в другой проект."""
    head = f"{source_path}{EDGE_ARROW}{target_path}{EDGE_SEP}{label or PLACEHOLDER}"
    return f"{head}{EDGE_SEP}{technology}" if technology else head


def edge_address_forms(
    source_path: str, target_path: str, label: str | None, technology: str | None
) -> list[str]:
    """Записи адреса связи, которые принимает ввоз: полная (её пишет выгрузка) и
    короче, по которым связь тоже различима (концы; концы и подпись). Человек или
    агент вправе написать кратчайшую."""
    ends = f"{source_path}{EDGE_ARROW}{target_path}"
    return [ends, f"{ends}{EDGE_SEP}{label or PLACEHOLDER}", edge_address(
        source_path, target_path, label, technology
    )]


# Стрелка Mermaid по виду сообщения: return — пунктир с возвратом, async —
# открытая стрелка «-)», forward/self — сплошная синхронная «->>».
def _arrow(kind: str) -> str:
    if kind == "return":
        return "-->>"
    if kind == "async":
        return "-)"
    return "->>"


def _indent(depth: int) -> str:
    return "    " * depth


@dataclass
class _Branch:
    row: int
    guard: str


@dataclass
class _Frag:
    kind: str
    from_row: int
    to_row: int
    guard: str
    branches: list[_Branch]


def detail_to_mermaid(
    detail: ProcessDetail,
    participant_addresses: Mapping[uuid.UUID, str] | None = None,
    doc_node_addresses: Mapping[uuid.UUID, str] | None = None,
) -> str:
    """participant_addresses — id участника → адрес его узла (строка «%% archmap-node:»
    перед участником); doc_node_addresses — id схемы → адрес её узла в привязке шага
    (вместо голого пути). Оба нужны только архиву; без них — прежний вывод."""
    lines: list[str] = ["sequenceDiagram"]

    # Участники в порядке order → алиасы P1, P2…
    parts = sorted(detail.participants, key=lambda p: p.order)
    alias: dict[object, str] = {}  # id участника → Pn (не узла: у
    # непривязанного участника узла нет, а имя он несёт в себе)
    for i, p in enumerate(parts):
        pid = f"P{i + 1}"
        alias[p.id] = pid
        address = (participant_addresses or {}).get(p.id)
        if address:
            lines.append(f"{_indent(1)}%% archmap-node: {sequence_text(address)}")
        lines.append(f"{_indent(1)}participant {pid} as {sequence_text(p.name) or pid}")

    # Сообщения по order → строки 0..N-1.
    msgs: list[MessageOut] = sorted(detail.messages, key=lambda m: m.order)

    # Фрагменты: order → индекс строки (число сообщений с меньшим order).
    orders = [m.order for m in msgs]

    def row_of(order: int) -> int:
        return sum(1 for o in orders if o < order)

    frags = [
        _Frag(
            kind=f.kind,
            from_row=row_of(f.from_order),
            to_row=row_of(f.to_order),
            guard=sequence_text(f.guard),
            # Ветви [иначе] со второй и дальше: у alt их сколько угодно (mermaid
            # принимает цепочку else любой длины — проверено парсером 11.15.0).
            branches=[
                _Branch(row=row_of(b.start_order), guard=sequence_text(b.guard)) for b in f.branches
            ],
        )
        for f in detail.fragments
    ]

    # depth — текущая глубина вложенности (1 = верхний уровень тела диаграммы).
    depth = 1

    for i, m in enumerate(msgs):
        # 1) Ветви [else] для alt, начинающиеся на строке i, — на отступ родителя.
        for f in frags:
            if f.kind != "alt":
                continue
            for b in f.branches:
                if b.row == i:
                    guard = f" {b.guard}" if b.guard else ""
                    lines.append(f"{_indent(depth - 1)}else{guard}")

        # 2) Открываем фрагменты, начинающиеся на строке i (внешние/широкие — раньше).
        opening = sorted((f for f in frags if f.from_row == i), key=lambda f: -f.to_row)
        for f in opening:
            guard = f" {f.guard}" if f.guard else ""
            lines.append(f"{_indent(depth)}{f.kind}{guard}")
            depth += 1

        # 3) Само сообщение. Привязка к схеме логики — отдельной строкой перед
        #    шагом (Ф7): адрес «путь узла / имя схемы», импорт сверяет его целиком.
        #    Связь, выбранная из нескольких подходящих, — тоже строкой перед шагом.
        frm = alias.get(m.from_participant_id)
        to = alias.get(m.to_participant_id)
        if frm and to:
            if m.edge_id and m.edge_candidates > 1 and m.edge_source_path and m.edge_target_path:
                edge = edge_address(
                    m.edge_source_path, m.edge_target_path, m.edge_label, m.technology
                )
                lines.append(f"{_indent(depth)}%% archmap-edge: {sequence_text(edge)}")
            if m.doc_id and m.doc_node_path and m.doc_name:
                node_addr = (doc_node_addresses or {}).get(m.doc_id, m.doc_node_path)
                addr = sequence_text(f"{node_addr} / {m.doc_name}")
                lines.append(f"{_indent(depth)}%% archmap-doc: {addr}")
            lines.append(f"{_indent(depth)}{frm}{_arrow(m.kind)}{to}: {sequence_text(m.caption) or PLACEHOLDER}")

        # 4) Закрываем фрагменты, заканчивающиеся на строке i (внутренние/узкие — раньше).
        closing = sorted((f for f in frags if f.to_row == i), key=lambda f: -f.from_row)
        for _f in closing:
            depth -= 1
            lines.append(f"{_indent(depth)}end")

    return "\n".join(lines)
