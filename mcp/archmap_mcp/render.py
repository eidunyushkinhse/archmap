"""Ответы инструментов — текстом, а не сырым JSON.

Почему так: инструменты читает языковая модель. Сырой ответ /nodes/graph несёт
uuid, версии, координаты и цепочки предков — для агента это шум, который он
оплачивает контекстом и в котором теряет суть. Здесь то же содержание
сворачивается в компактный текст: дерево с отступами, связи стрелками, планы —
счётчиками и списком.

Uuid остаются там, где агент обязан ими оперировать дальше (правки узла/связи),
и убираются оттуда, где нужен только смысл.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any

# Форма словами интерфейса (nodeTerms.SHAPE_LABEL): поле «форма» в вопросах ввоза.
SHAPE_WORD = {
    "service": "сервис",
    "database": "база данных",
    "broker": "брокер",
    "person": "пользователь",
}
# Статус жизненного цикла словами интерфейса (graph/colors.STATUS_META); «существует»
# в строке объекта не пишется.
STATUS_WORD = {"existing": "", "planned": "проектируется", "deprecated": "выводится"}


def type_word(node: dict[str, Any]) -> str:
    """Тип объекта словами интерфейса (nodeTerms.typeOf): у сервиса — по действующему
    элементу из ответа сервера, без него — «контейнер», как в интерфейсе."""
    shape = str(node.get("shape") or "")
    if shape != "service":
        return SHAPE_WORD.get(shape, shape)
    return ELEMENT_WORD.get(str(node.get("element_effective")), ELEMENT_WORD["container"])


def node_line(node: dict[str, Any], *, with_id: bool = True, marker: str | None = None) -> str:
    """Строка объекта: имя, тип, технология, статус, внешность, id. marker — слово
    в скобках сразу после имени, отдельно от свойств (дерево ставит так пометку
    пустой системы)."""
    bits: list[str] = []
    shape = type_word(node)
    if shape:
        bits.append(shape)
    if node.get("role"):
        bits.append(str(node["role"]))
    if node.get("technology"):
        bits.append(str(node["technology"]))
    status = STATUS_WORD.get(str(node.get("status")), "")
    if status:
        bits.append(status)
    if node.get("is_external"):
        bits.append("внешний")
    tail = f" [{', '.join(bits)}]" if bits else ""
    ident = f"  id={node['id']}" if with_id and node.get("id") else ""
    mark = f" ({marker})" if marker else ""
    return f"{node.get('name', '?')}{mark}{tail}{ident}"


# ── Элемент архитектуры (docs/plan-c4-elements.md) ────────────────────────────
#
# Система — группа контейнеров, сама не запускается; контейнер запускается отдельно, и
# его вложенные объекты — компоненты. Действующий элемент (element_effective) сервер
# отдаёт готовым: MCP его не вычисляет, только называет словом и ищет имя контейнера
# среди предков, которые уже пришли в /nodes/all.
ELEMENT_WORD = {"system": "система", "container": "контейнер", "component": "компонент"}
# Пустая система — объект без вложенных с элементом «система» (сервер с 0.11.1 читает его
# системой, Р39): агенту важно знать, что внутри пока ничего нет.
EMPTY_SYSTEM = "система без контейнеров"
# Внешний объект без вложенных, который сервер читает системой (Р42, MCP 0.11.2), — чёрный
# ящик чужого продукта, а не недоделанная система: «без контейнеров» про него не пишем.
EXTERNAL_SYSTEM = "внешняя система"


def _leaf_system(node: dict[str, Any]) -> bool:
    """Действующий элемент «система» у объекта без вложенных (has_children из ответа
    сервера; MCP элемент не вычисляет)."""
    return node.get("element_effective") == "system" and node.get("has_children") is False


def empty_system(node: dict[str, Any]) -> bool:
    """Пустая система: своя система без вложенных. Внешняя — не пустая, а чёрный ящик
    (external_system)."""
    return _leaf_system(node) and not node.get("is_external")


def external_system(node: dict[str, Any]) -> bool:
    """Внешняя система без вложенных: внешний объект, который сервер читает системой."""
    return _leaf_system(node) and bool(node.get("is_external"))


def element_line(node: dict[str, Any], container: str | None = None) -> str | None:
    """Строка «Элемент архитектуры: …» по действующему элементу; у компонента — с
    именем его контейнера, если оно известно; у пустой системы — «система без
    контейнеров». Сервер, который элемента не знает, поля не отдаёт — тогда строки нет;
    у «Пользователя» элемента нет — строки нет тоже."""
    value = node.get("element_effective")
    if value is None:
        return None
    word = ELEMENT_WORD.get(str(value), str(value))
    if empty_system(node):
        word = EMPTY_SYSTEM
    if value == "component" and container:
        word += f" контейнера «{container}»"
    return f"Элемент архитектуры: {word}"


def container_of(node: dict[str, Any], by_id: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """Ближайший предок с действующим элементом «контейнер» — по данным сервера, обход с
    seen (данные бывают циклическими)."""
    seen: set[str] = {str(node.get("id"))}
    parent = node.get("parent_id")
    cur = by_id.get(str(parent)) if parent else None
    while cur is not None and str(cur["id"]) not in seen:
        if cur.get("element_effective") == "container":
            return cur
        seen.add(str(cur["id"]))
        parent = cur.get("parent_id")
        cur = by_id.get(str(parent)) if parent else None
    return None


def container_name(node: dict[str, Any], by_id: dict[str, dict[str, Any]]) -> str | None:
    """Имя ближайшего контейнера среди предков (container_of)."""
    holder = container_of(node, by_id)
    return str(holder.get("name", "?")) if holder is not None else None


# ── Якорь объекта (docs/plan-anchor-ux.md) ───────────────────────────────────
#
# Якорь — чем ArchMap опознаёт объект при обновлениях из кода (мердж нескольких
# файлов, догрузка архивов, синк). Видов ровно два: КОД (репозиторий и путь в
# нём) и ИМЯ ЗАВИСИМОСТИ (как продукт сам называет базу, брокер или соседний
# продукт). Слова здесь — ДОСЛОВНАЯ копия словаря интерфейса
# (frontend/src/components/anchor/anchorText.ts): агент и человек обязаны
# называть одно и то же одинаково, иначе разговор о схеме расходится с тем, что
# пользователь видит на экране (инвариант N36 docs/specs/node.md).

KIND_LABEL = {"code": "код", "dependency": "имя зависимости"}
BASIS_LABEL = {"code": "по коду", "dependency": "по имени зависимости", "name": "по имени"}
NO_ANCHOR = "нет, объект опознаётся по имени"


def anchor_kind(source: dict[str, Any] | None) -> str | None:
    """Вид источника словом-ключом: code | dependency | None (источника нет)."""
    if not source:
        return None
    if source.get("repo"):
        return "code"
    return "dependency" if source.get("host") else None


def anchor_readable(source: dict[str, Any]) -> str:
    """Источник в человеческий вид: «github.com/org/repo, путь src/api» / «payments»."""
    if source.get("repo"):
        path = source.get("path")
        return f"{source['repo']}, путь {path}" if path else str(source["repo"])
    return str(source.get("host") or "")


def anchor_value(source: dict[str, Any] | None) -> str:
    """Значение поля «Источник»: вид и сам источник либо объяснение последствия."""
    kind = anchor_kind(source)
    if not source or not kind:
        return NO_ANCHOR
    return f"{KIND_LABEL[kind]} {anchor_readable(source)}"


def anchor_line(node: dict[str, Any]) -> str:
    """Строка карточки объекта. Читаем разобранный source, а не source_ref:
    ключ хранения — внутренность, агенту незачем разбирать его самому."""
    return f"Источник: {anchor_value(node.get('source'))}"


# ── Статус страницы объекта (docs/tasks/page-status.md) ───────────────────────
#
# Статус ДОКУМЕНТАЦИИ, а не жизненный цикл (тот — STATUS_WORD выше). Слова — те же,
# что на пилюле страницы (frontend/src/components/nodeTerms.ts, APPROVAL_LABEL),
# строчными: агент и человек называют статус одинаково.
APPROVAL_WORD = {"in_progress": "в работе", "approved": "согласовано"}


def approval_units(node: dict[str, Any], all_nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Позиции счётчика статуса страницы. Сервер с элементами архитектуры: у системы
    статус складывается из вложенных объектов любой глубины, кроме вложенных систем
    (контейнеры, компоненты, «Пользователи»), — обход потомков с seen (данные бывают
    циклическими). Старый сервер (поля element_effective нет): прямые дети, как раньше."""
    if "element_effective" not in node:
        return [n for n in all_nodes if str(n.get("parent_id")) == str(node["id"])]
    kids: dict[str, list[dict[str, Any]]] = {}
    for n in all_nodes:
        if n.get("parent_id"):
            kids.setdefault(str(n["parent_id"]), []).append(n)
    out: list[dict[str, Any]] = []
    seen = {str(node["id"])}
    stack = list(reversed(kids.get(str(node["id"]), [])))
    while stack:
        cur = stack.pop()
        if str(cur["id"]) in seen:
            continue
        seen.add(str(cur["id"]))
        if cur.get("element_effective") != "system":
            out.append(cur)
        stack.extend(reversed(kids.get(str(cur["id"]), [])))
    return out


def approval_line(node: dict[str, Any], units: list[dict[str, Any]]) -> str | None:
    """Строка карточки «Статус страницы: …». У контейнера (в том числе с компонентами),
    компонента и «Пользователя» — свой статус; у системы — статус, вычисленный сервером
    (approval_effective), и счётчик согласованных единиц (approval_units). Старый сервер
    без элементов архитектуры — по наличию детей, со счётчиком прямых детей, теми же
    словами. Сервер, который статуса страниц не знает, поля не отдаёт — тогда строки
    нет: выдуманное «в работе» было бы неправдой."""
    value = node.get("approval_effective")
    if value is None:
        return None
    word = APPROVAL_WORD.get(str(value), str(value))
    done = sum(1 for c in units if c.get("approval_effective") == "approved")
    if "element_effective" not in node:
        if not node.get("has_children"):
            return f"Статус страницы: {word}"
        return (
            f"Статус страницы: {word} (складывается из вложенных объектов, "
            f"согласовано {done} из {len(units)})"
        )
    if node.get("element_effective") != "system":
        return f"Статус страницы: {word}"
    if external_system(node):
        # Внешнее не согласуют (Р42): «согласовывать пока нечего» звучало бы упрёком.
        return f"Статус страницы: не ведётся, потому что это {EXTERNAL_SYSTEM}"
    if not units:
        # Система без единиц (пустая или с одними вложенными системами) не согласована:
        # «0 из 0» читалось бы как «всё согласовано».
        return (
            f"Статус страницы: {word} (складывается из вложенных объектов, согласовывать "
            "пока нечего)"
        )
    return (
        f"Статус страницы: {word} (складывается из вложенных объектов, "
        f"согласовано {done} из {len(units)})"
    )


# ── Размещение на площадках (docs/tasks/deployment-view.md) ───────────────────
#
# Площадка — где крутится объект: облако, кластер, ВМ, сервер. В карточке объекта —
# только имена (строка «Размещение» страницы объекта); вид площадки словом — в
# archmap_deployment, где площадки показываются деревом. Один словарь на модуль.
SITE_KIND_WORD = {
    "cloud": "облако",
    "kubernetes": "Kubernetes",
    "vm": "виртуальная машина",
    "physical": "физический сервер",
    "other": "другое",
}
NO_SITES = (
    "Площадок нет: размещение задаётся на холсте «Развёртывание» или разделом "
    "deployment в YAML импорта"
)
PLACEMENT_CAP = 20  # объектов на площадку и в «Без размещения»: дальше — счётчиком


def _site_name(s: dict[str, Any]) -> str:
    """Площадка строкой карточки: «Кластер prod (в Облако)»; у системы площадка, где
    стоит часть её контейнеров, — «(в Облако, часть контейнеров)» / «(часть
    контейнеров)», те же слова, что строка «Размещение» страницы объекта."""
    notes = [f"в {s['parent_name']}"] if s.get("parent_name") else []
    if s.get("partial"):
        notes.append("часть контейнеров")
    name = str(s.get("name", "?"))
    return f"{name} ({', '.join(notes)})" if notes else name


def placement_line(node: dict[str, Any], container: dict[str, Any] | None = None) -> str | None:
    """Строка карточки «Размещение: Кластер prod (в Облако), ВМ-2» — площадки объекта
    (NodeResponse.sites); у системы — площадки её контейнеров, частичные помечены.
    Пусто — строки нет.

    У компонента своего размещения не бывает: он стоит там же, где его контейнер, и
    строка та же, что в свойствах интерфейса (решение архитектора 2026-10-31) —
    «Размещение: Облако — как у контейнера «orders»», без площадок контейнера —
    «Размещение: как у контейнера «orders»». container — узел контейнера, если он уже
    загружен (карточка берёт его из /nodes/all, без своего запроса); имя — из
    container_name ответа узла. Своих площадок компоненту не задать: в
    archmap_deployment с node_id — «Размещения нет: это компонент — площадки задаются
    контейнеру «orders»», по смыслу то же."""
    if node.get("element_effective") == "component":
        name = node.get("container_name") or (container or {}).get("name")
        if not name:
            return None
        held = list((container or {}).get("sites") or [])
        if not held:
            return f"Размещение: как у контейнера «{name}»"
        where = ", ".join(_site_name(s) for s in held)
        return f"Размещение: {where} (как у контейнера «{name}»)"
    sites = list(node.get("sites") or [])
    if not sites:
        return None
    return "Размещение: " + ", ".join(_site_name(s) for s in sites)


def site_label(site: dict[str, Any]) -> str:
    """Площадка строкой дерева: «Облако [облако, Yandex Cloud]»."""
    bits = [SITE_KIND_WORD.get(str(site.get("kind")), str(site.get("kind") or ""))]
    if site.get("technology"):
        bits.append(str(site["technology"]))
    return f"{site.get('name', '?')} [{', '.join(b for b in bits if b)}]"


def site_paths(sites: list[dict[str, Any]]) -> dict[str, str]:
    """id площадки → путь от корневой («Облако / Кластер prod»); подъём с seen."""
    by_id = {str(s["id"]): s for s in sites}
    out: dict[str, str] = {}
    for sid, site in by_id.items():
        parts: list[str] = []
        seen: set[str] = set()
        cur: dict[str, Any] | None = site
        while cur is not None and str(cur["id"]) not in seen:
            seen.add(str(cur["id"]))
            parts.append(str(cur.get("name", "?")))
            parent = cur.get("parent_id")
            cur = by_id.get(str(parent)) if parent else None
        out[sid] = " / ".join(reversed(parts))
    return out


def _objects(n: int) -> str:
    return f"{n} {_plural(n, ('объект', 'объекта', 'объектов'))}"


def _containers(n: int) -> str:
    return f"{n} {_plural(n, ('контейнер', 'контейнера', 'контейнеров'))}"


def _placement_role(n: dict[str, Any]) -> str | None:
    """Чем узел считается в размещении (Р16 эпика элементов архитектуры): "unit" —
    единица, контейнер (лист или с компонентами), площадки хранит сам; "system" —
    складывает площадки своих единиц; None — размещения нет (компонент,
    «Пользователь»). Элемент — от сервера (element_effective), MCP его не вычисляет;
    старый сервер поля не шлёт — тогда, как раньше: узел с детьми — система, лист —
    единица."""
    if n.get("shape") == "person":
        return None
    if "element_effective" in n:
        return {"container": "unit", "system": "system"}.get(str(n.get("element_effective")))
    return "system" if n.get("has_children") else "unit"


def _site_members(
    nodes: list[dict[str, Any]],
) -> dict[str, list[tuple[dict[str, Any], int, bool]]]:
    """Состав площадок: площадка → [(узел, единиц в нём, целиком ли)]. Единица —
    контейнер, лист или с компонентами, — одной строкой на каждой своей площадке:
    внутрь не спускаемся, компоненты не размещаются. Система, все единицы которой стоят
    на одном наборе площадок (sites без partial), — одной строкой «целиком» со счётчиком
    единиц; иначе — её единицы по отдельности."""
    kids_of: dict[str | None, list[dict[str, Any]]] = {}
    for n in nodes:
        parent = str(n["parent_id"]) if n.get("parent_id") else None
        kids_of.setdefault(parent, []).append(n)
    members: dict[str, list[tuple[dict[str, Any], int, bool]]] = {}

    def units(n: dict[str, Any], seen: set[str]) -> int:
        """Единиц в поддереве системы n (сквозь вложенные системы); её узлы ложатся в
        seen — система, взятая целиком, второй раз (по списку всех узлов) не
        обходится."""
        total = 0
        for k in kids_of.get(str(n["id"]), []):
            kid = str(k["id"])
            if kid in seen:
                continue
            seen.add(kid)
            role = _placement_role(k)
            if role == "unit":
                total += 1
            elif role == "system":
                total += units(k, seen)
        return total

    def walk(n: dict[str, Any], seen: set[str]) -> None:
        nid = str(n["id"])
        if nid in seen:
            return
        seen.add(nid)
        role = _placement_role(n)
        placed = list(n.get("sites") or [])
        if role == "unit":
            for s in placed:
                members.setdefault(str(s["id"]), []).append((n, 1, False))
            return
        if role != "system":
            return
        if placed and not any(s.get("partial") for s in placed):
            count = units(n, seen)
            for s in placed:
                members.setdefault(str(s["id"]), []).append((n, count, True))
            return
        for k in kids_of.get(nid, []):
            walk(k, seen)

    seen: set[str] = set()
    for root in kids_of.get(None, []):
        walk(root, seen)
    for n in nodes:  # узлы в цикле родителей (страховка) — как корневые
        walk(n, seen)
    return members


def deployment_tree(sites: list[dict[str, Any]], nodes: list[dict[str, Any]]) -> list[str]:
    """Площадки деревом с составом (archmap_deployment без объекта).

    Под площадкой — что на ней стоит: единица (контейнер, и с компонентами) одной
    строкой без хвоста, цельная система — одной строкой «система целиком, N контейнеров»
    по числу её единиц, иначе единицы по отдельности (_site_members). Затем «Без размещения» —
    единицы без площадок: компонентов и «Пользователей» там нет, размещения у них не
    бывает. nodes — /nodes/all: sites единицы — её площадки, системы — площадки её
    единиц."""
    by_id = {str(n["id"]): n for n in nodes}
    own = _site_members(nodes)
    ids = {str(s["id"]) for s in sites}
    kids: dict[str | None, list[dict[str, Any]]] = {}
    for s in sites:
        parent = str(s["parent_id"]) if s.get("parent_id") and str(s["parent_id"]) in ids else None
        kids.setdefault(parent, []).append(s)

    out: list[str] = []
    seen: set[str] = set()

    def walk(site: dict[str, Any], depth: int) -> None:
        sid = str(site["id"])
        if sid in seen:
            return
        seen.add(sid)
        pad = "  " * depth
        members = sorted(own.get(sid, []), key=lambda m: path_of(str(m[0]["id"]), by_id))
        total = sum(c for _n, c, _whole in members)
        out.append(f"{pad}{site_label(site)} · {_objects(total) if members else 'пусто'}")
        for n, c, whole in members[:PLACEMENT_CAP]:
            tail = f" (система целиком, {_containers(c)})" if whole else ""
            out.append(f"{pad}  • {path_of(str(n['id']), by_id)}{tail}  id={n['id']}")
        if len(members) > PLACEMENT_CAP:
            out.append(f"{pad}  и ещё {len(members) - PLACEMENT_CAP}")
        for k in sorted(kids.get(sid, []), key=lambda s: str(s.get("name"))):
            walk(k, depth + 1)

    for root in sorted(kids.get(None, []), key=lambda s: str(s.get("name"))):
        walk(root, 0)
    for s in sites:  # площадки в цикле вложенности (страховка) — корневыми
        walk(s, 0)

    unplaced = sorted(
        path_of(str(n["id"]), by_id) + f"  id={n['id']}"
        for n in nodes
        if _placement_role(n) == "unit" and not n.get("sites")
    )
    if not unplaced:
        out.append("Без размещения: нет, все объекты стоят на площадках")
        return out
    out.append(f"Без размещения: {_objects(len(unplaced))}")
    out.extend(f"  • {u}" for u in unplaced[:PLACEMENT_CAP])
    if len(unplaced) > PLACEMENT_CAP:
        out.append(f"  и ещё {len(unplaced) - PLACEMENT_CAP}")
    return out


def node_placement(
    node: dict[str, Any], by_id: dict[str, dict[str, Any]], sites: list[dict[str, Any]]
) -> list[str]:
    """Размещение одного объекта (archmap_deployment с node_id): путь объекта, затем
    площадки путями с видом; у системы это площадки её единиц, и где стоит часть —
    пометка «часть контейнеров». У компонента размещения нет: строка называет контейнер,
    которому задаются площадки, — тем же словом, что отказ сервера."""
    out = [f"Путь: {path_of(str(node['id']), by_id)}  id={node['id']}"]
    if node.get("shape") == "person":
        out.append("Размещения нет: пользователь живёт вне системы")
        return out
    if node.get("element_effective") == "component":
        holder = container_name(node, by_id)
        out.append(
            f"Размещения нет: это компонент, а площадки задаются контейнеру «{holder}»"
            if holder
            else "Размещения нет: это компонент, а площадки задаются его контейнеру"
        )
        return out
    if empty_system(node):
        out.append(f"Размещения нет: это {EMPTY_SYSTEM}, а площадки задаются её контейнерам")
        return out
    if external_system(node):
        out.append(f"Размещения нет: {EXTERNAL_SYSTEM}")
        return out
    placed = list(node.get("sites") or [])
    if not placed:
        out.append("Размещение: не указано")
        return out
    paths = site_paths(sites)
    by_site = {str(s["id"]): s for s in sites}
    out.append(f"Размещение ({len(placed)} {_plural(len(placed), ('площадка', 'площадки', 'площадок'))}):")
    for e in placed:
        sid = str(e.get("id"))
        site = by_site.get(sid, e)
        label = site_label({**site, "name": paths.get(sid, e.get("name", "?"))})
        if e.get("partial"):
            label += " (часть контейнеров)"
        out.append(f"  • {label}")
    return out


def anchor_note(source: dict[str, Any] | None) -> str:
    """Источник НОВОГО объекта строкой: с ним — какой именно, без него — последствие."""
    kind = anchor_kind(source)
    if source and kind:
        return f"источник: {KIND_LABEL[kind]} {anchor_readable(source)}"
    return "источника нет, объект будет опознаваться по имени"


def basis_label(basis: str, path: str | None = None) -> str:
    """Чем два объекта признаны одним. Для «по имени» дописываем ГДЕ: имя решает
    только внутри своего контейнера, и без этого фраза обещает больше, чем сделал
    матчер."""
    if basis != "name":
        return BASIS_LABEL.get(basis, basis)
    parent = " / ".join((path or "").split(" / ")[:-1])
    return f"по имени внутри «{parent}»" if parent else "по имени на верхнем уровне"


def tree(nodes: list[dict[str, Any]], *, with_ids: bool = True) -> str:
    """Дерево объектов отступами. Порядок — по имени внутри уровня: агенту важна
    предсказуемость вывода, а не порядок вставки."""
    kids: dict[str | None, list[dict[str, Any]]] = {}
    for n in nodes:
        kids.setdefault(n.get("parent_id"), []).append(n)
    for group in kids.values():
        group.sort(key=lambda n: str(n.get("name", "")))

    lines: list[str] = []

    def walk(parent: str | None, depth: int) -> None:
        for n in kids.get(parent, []):
            # Тип стоит в скобках строки (node_line, MCP 0.13.2). Маркер — только у
            # пустой системы: агенту важно знать, что внутри пока ничего нет.
            marker = EMPTY_SYSTEM if empty_system(n) else None
            lines.append("  " * depth + "• " + node_line(n, with_id=with_ids, marker=marker))
            walk(str(n["id"]), depth + 1)

    walk(None, 0)
    return "\n".join(lines) if lines else "(объектов нет)"


def edges(edge_list: list[dict[str, Any]], names: dict[str, str], *, with_ids: bool = True) -> str:
    """Связи стрелками: «A → B [подпись, технология, канал]»."""
    if not edge_list:
        return "(связей нет)"
    out: list[str] = []
    for e in sorted(
        edge_list,
        key=lambda e: (names.get(str(e.get("source_id")), ""), names.get(str(e.get("target_id")), "")),
    ):
        bits = [str(e[k]) for k in ("label", "technology") if e.get(k)]
        # is_synchronous: null = синхронная по умолчанию, явное false — событие.
        if e.get("is_synchronous") is False:
            bits.append("асинхронная")
        tail = f" [{', '.join(bits)}]" if bits else ""
        ident = f"  id={e['id']}" if with_ids and e.get("id") else ""
        src = names.get(str(e.get("source_id")), "?")
        tgt = names.get(str(e.get("target_id")), "?")
        out.append(f"{src} → {tgt}{tail}{ident}")
    return "\n".join(out)


def path_of(node_id: str, by_id: dict[str, dict[str, Any]]) -> str:
    """Путь объекта от корня — тот же вид, что в интерфейсе («A / B / C»)."""
    parts: list[str] = []
    cur: dict[str, Any] | None = by_id.get(node_id)
    seen: set[str] = set()
    while cur is not None and str(cur["id"]) not in seen:
        seen.add(str(cur["id"]))
        parts.append(str(cur.get("name", "?")))
        parent = cur.get("parent_id")
        cur = by_id.get(str(parent)) if parent else None
    return " / ".join(reversed(parts))


def _plural(n: int, forms: tuple[str, str, str]) -> str:
    """Русское согласование числительного (зеркало ui/plural.ts фронта)."""
    tens = n % 100
    if 11 <= tens <= 14:
        return forms[2]
    ones = n % 10
    if ones == 1:
        return forms[0]
    if 2 <= ones <= 4:
        return forms[1]
    return forms[2]


# Почему пометка не срослась. Слова — дословно из панели SchemaAlerts.tsx
# (REF_REASON / CHANNEL_REASON): агент и человек обязаны называть проблему
# одинаково, иначе разговор о схеме идёт на двух языках.
DATA_REASON = {
    "unknown_table": "таблица не найдена",
    "ambiguous": "таблица с таким именем есть в нескольких базах, укажите «база / таблица»",
    "unknown_column": "колонки нет в таблице",
}
CHANNEL_REASON = {
    "unknown_channel": "канал не найден у брокеров проекта",
    "ambiguous": "канал с таким именем есть у нескольких брокеров, укажите «брокер / канал»",
    "unknown_field": "поля нет в канале",
}
# Пометка «зависит от:» причины не несёт — она единственная (AL33): параметра нет у
# ближайшего контейнера владельца схемы. Текст зависит только от того, ГДЕ искали, и,
# как в панели (SchemaAlerts.configReason), называет ОБА выхода: описать ручку или
# переписать фразу.
CONFIG_REASON = (
    "параметра нет в конфигурации объекта. Опишите его, а если это обычная фраза, "
    "уберите двоеточие после «зависит от»"
)
CONFIG_REASON_SYSTEM = (
    "схема у системы, а параметры хранятся у контейнера. Перенесите схему "
    "контейнеру или компоненту, а если это обычная фраза, уберите двоеточие после "
    "«зависит от»"
)
CONFIG_REASON_CONTAINER = (
    "параметра нет в конфигурации контейнера «{name}». Опишите его там, а если это "
    "обычная фраза, уберите двоеточие после «зависит от»"
)


# Совет «Систем и контейнеров со своей документацией» по элементу архитектуры записи и
# место фактов компонента — дословно из панели (OWN_DOCS_HINT и раздел «Конфигурация и
# спецификации у компонентов» в SchemaAlerts.tsx).
OWN_DOCS_HINT = {
    "system": (
        "спецификацию, конфигурацию и схемы логики можно перенести контейнерам этой "
        "системы"
    ),
    "container": "схемы логики описывают код компонентов, поэтому перенесите их компонентам",
}
COMPONENT_FACTS_HINT = "можно собрать у контейнера «{name}»"
# Только площадки: сбор их не переносит, площадки задают контейнеру.
COMPONENT_SITES_HINT = "площадки можно задать контейнеру «{name}»"
# Чем закрыть рекомендацию (MCP 0.12.0): инструмент по имени и объект, с которого его
# звать. Хвост — только у MCP, слова панели выше не меняются.
TRANSFER_TAIL = " (archmap_transfer_docs_preview, node_id={node_id})"
COLLECT_TAIL = " (archmap_collect_facts_preview, node_id={node_id})"


def own_docs_line(record: dict[str, Any]) -> str:
    """Строка AL24: имя, совет по элементу и инструмент переноса. Сервер без элементов
    архитектуры поля не шлёт — тогда, как раньше, одно имя (и переноса у него нет)."""
    hint = OWN_DOCS_HINT.get(str(record.get("element_effective")))
    if not hint:
        return str(record["node_name"])
    return f"{record['node_name']} ({hint})" + TRANSFER_TAIL.format(node_id=record["node_id"])


def component_facts_line(record: dict[str, Any]) -> str:
    """Строка AL36: компонент, что у него осталось и контейнер, куда это перенести.
    Порядок слов — как на панели: конфигурация, спецификация, площадки; сервер без
    флага площадок его не шлёт — слова нет."""
    facts = ", ".join(
        word
        for flag, word in (
            ("has_config", "конфигурация"),
            ("has_spec", "спецификация"),
            ("has_sites", "площадки"),
        )
        if record.get(flag)
    )
    # Сбор переносит конфигурацию и спецификацию; площадки компонента он не трогает —
    # у строки только с площадками другая подсказка и нет хвоста сбора.
    has_facts = bool(record.get("has_config") or record.get("has_spec"))
    hint = (COMPONENT_FACTS_HINT if has_facts else COMPONENT_SITES_HINT).format(
        name=record.get("container_name") or ""
    )
    collectable = has_facts and record.get("container_id")
    tail = COLLECT_TAIL.format(node_id=record["container_id"]) if collectable else ""
    return f"{record['node_name']} · {facts} ({hint}){tail}"


def config_reason(record: dict[str, Any]) -> str:
    """Причина записи AL33 по месту поиска: сам владелец схемы, его контейнер или
    нигде (владелец — система). Сервер без поля container_id (до эпика «Элемент
    архитектуры») искал только у владельца — тогда текст прежний."""
    if "container_id" not in record or record["container_id"] == record.get("node_id"):
        return CONFIG_REASON
    if record["container_id"] is None:
        # Схему переносят с системы её вложенным объектам — тем же инструментом, что AL24.
        return CONFIG_REASON_SYSTEM + TRANSFER_TAIL.format(node_id=record.get("node_id"))
    return CONFIG_REASON_CONTAINER.format(name=record.get("container_name") or "")


def _caption(item: dict[str, Any]) -> str:
    return f"«{item['caption']}»" if item.get("caption") else "без подписи"


UNKNOWN_ALERTS_SHOWN = 5  # записей незнакомого класса в блоке: дальше — счётчиком


def _unknown_alert_blocks(data: dict[str, Any], known: set[str]) -> list[tuple[str, int]]:
    """Классы замечаний, которых этот MCP-сервер не знает: (блок, число записей).

    Слов панели для них у клиента нет, поэтому заголовок — ключ ответа, а записи —
    как пришли (JSON строкой): сырое честнее, чем ничего."""
    out: list[tuple[str, int]] = []
    for key, value in data.items():
        if key in known or not isinstance(value, list) or not value:
            continue
        lines = [
            json.dumps(item, ensure_ascii=False) if isinstance(item, dict | list) else str(item)
            for item in value[:UNKNOWN_ALERTS_SHOWN]
        ]
        if len(value) > UNKNOWN_ALERTS_SHOWN:
            lines.append(f"и ещё {len(value) - UNKNOWN_ALERTS_SHOWN}")
        head = (
            f"«{key}» ({len(value)}). Этот класс рекомендаций MCP-серверу незнаком, потому что "
            "сервер ArchMap новее. Обновите MCP-сервер. Записи как есть:"
        )
        out.append((head + "\n" + "\n".join("  • " + line for line in lines), len(value)))
    return out


CODE_CHANGE_NODES_SHOWN = 5  # объектов репозитория в строке напоминания, дальше числом


def code_change_line(c: dict[str, Any]) -> str:
    """Напоминание о слиянии (AL37): репозиторий, сколько слияний и с какого дня, коммиты
    (между ними агент смотрит, что поменялось) и затронутые объекты."""
    merges = int(c.get("merges") or 0)
    since = str(c.get("first_at") or "")[:10]
    line = f"{c.get('repo')}: {merges} {_plural(merges, ('слияние', 'слияния', 'слияний'))}"
    line += f" с {since}" if since else ""
    first, last = c.get("first_commit"), c.get("last_commit")
    if first and last and first != last:
        line += f", коммиты {str(first)[:8]}…{str(last)[:8]}"
    elif last or first:
        line += f", коммит {str(last or first)[:8]}"
    if c.get("branch"):
        line += f" в {c['branch']}"
    nodes: list[dict[str, Any]] = c.get("nodes") or []
    names = ", ".join(str(n.get("node_name")) for n in nodes[:CODE_CHANGE_NODES_SHOWN])
    rest = len(nodes) - CODE_CHANGE_NODES_SHOWN
    line += f". Объекты: {names}" + (f" и ещё {rest}" if rest > 0 else "")
    return (
        line + ". Напоминание снимет обновление из кода с объектами этого репозитория "
        "(archmap_sync_preview, затем archmap_sync_apply)"
    )


def alerts(data: dict[str, Any]) -> str:
    """Рекомендации проекта — 17 классов в порядке, заголовках и словах панели
    SchemaAlerts.tsx (решение 7 плана эпика «Доработка MCP-сервера»).

    Читается это агентом, а показывается человеку панелью — значит и называться
    должно одинаково: расхождение слов дороже любой экономии контекста.

    Все списки берутся через .get(..., []): сервер старше клиента новых классов не
    отдаёт вовсе, и рендер обязан это пережить, а не упасть на KeyError. Обратный
    случай — сервер НОВЕЕ клиента: незнакомый непустой список печатается общим
    блоком (ключ, число записей, первые записи как есть), а не глотается — иначе
    агент прочёл бы «Рекомендаций нет», пока панель горит (камень 24
    docs/plan-c4-elements.md).
    """
    known: set[str] = set()

    def lst(key: str) -> list[dict[str, Any]]:
        known.add(key)
        value = data.get(key) or []
        return list(value) if isinstance(value, list) else []

    code_changes = lst("code_changes")
    disconnected = lst("disconnected_nodes")
    intermediate = lst("intermediate_edges")
    descendant = lst("descendant_edges")
    isolated = lst("isolated_groups")
    container_own = lst("container_own_docs")
    component_facts = lst("component_facts")
    data_refs = lst("unresolved_data_refs")
    channel_refs = lst("unresolved_channel_refs")
    config_refs = lst("unresolved_config_refs")
    broker_edges = lst("broker_edge_channels")
    dangling = lst("dangling_messages")
    orphan_legs = lst("orphan_legs")
    unbound = lst("unbound_participants")
    unlinked = lst("unlinked_messages")
    undescribed = lst("undescribed_docs")
    persons_inside = lst("persons_inside")

    blocks: list[str] = []

    def add(title: str, items: list[str]) -> None:
        if items:
            blocks.append(f"{title} ({len(items)}):\n" + "\n".join("  • " + i for i in items))

    def end(name: str, marked: bool) -> str:
        """Конец связи: проблемный выделяется кавычками — в панели он подсвечен."""
        return f"«{name}»" if marked else name

    add("Документацию пора обновить", [code_change_line(c) for c in code_changes])
    add("Объекты без связей", [str(d["node_name"]) for d in disconnected])
    add(
        "Связи в систему или контейнер",
        [
            f"{end(str(e['source_name']), bool(e.get('source_is_intermediate')))} → "
            f"{end(str(e['target_name']), bool(e.get('target_is_intermediate')))}"
            for e in intermediate
        ],
    )
    add(
        "Связи с собственной частью",
        [
            f"{e['source_name']} → {e['target_name']}: "
            f"«{e['source_name'] if e.get('source_is_part') else e['target_name']}» и так "
            f"входит в «{e['target_name'] if e.get('source_is_part') else e['source_name']}». "
            "Связь лишняя, поэтому её можно удалить или перенести на другой объект"
            for e in descendant
        ],
    )
    add(
        "Изолированные группы",
        [
            f"Группа {i + 1}: " + ", ".join(str(x) for x in g.get("node_names", []))
            for i, g in enumerate(isolated)
        ],
    )
    add("Системы и контейнеры со своей документацией", [own_docs_line(c) for c in container_own])
    add(
        "Конфигурация и спецификации у компонентов",
        [component_facts_line(c) for c in component_facts],
    )
    add(
        "Обращения к неописанным данным",
        [
            f"{r['node_name']} · {r['doc_name']}: «{r['ref']}»: "
            f"{DATA_REASON.get(str(r.get('reason')), str(r.get('reason')))}"
            for r in data_refs
        ],
    )
    add(
        "Обращения к неописанным каналам",
        [
            f"{r['node_name']} · {r['doc_name']}: «{r['ref']}»: "
            f"{CHANNEL_REASON.get(str(r.get('reason')), str(r.get('reason')))}"
            for r in channel_refs
        ],
    )
    add(
        "Обращения к неописанным параметрам",
        [
            f"{r['node_name']} · {r['doc_name']}: «{r['ref']}»: {config_reason(r)}"
            for r in config_refs
        ],
    )
    add(
        "Связи с брокером без канала",
        [
            f"{b['source_name']} → {b['target_name']}: "
            + (
                "канал не указан"
                if b.get("reason") == "missing"
                else f"канал «{b.get('channel')}» не найден у брокера «{b['broker_name']}»"
            )
            for b in broker_edges
        ],
    )
    add(
        "Незадокументированные сообщения",
        [f"{m['process_name']}: {_caption(m)} ({m['from_name']} → {m['to_name']})" for m in dangling],
    )
    add(
        "Ответ на асинхронном канале",
        [
            f"{m['process_name']}: {_caption(m)} ({m['from_name']} → {m['to_name']}"
            + (f" · канал «{m['edge_label']}»" if m.get("edge_label") else "")
            + ")"
            for m in orphan_legs
        ],
    )
    add(
        "Незадокументированные участники",
        [f"{p['process_name']}: {p['name']}" for p in unbound],
    )
    add(
        "Шаги без схемы логики",
        [f"{m['process_name']}: {_caption(m)} ({m['from_name']} → {m['to_name']})" for m in unlinked],
    )
    add(
        "Объекты с неописанными схемами логики",
        [
            f"{u['node_name']}: {u['count']} {_plural(int(u['count']), ('схема', 'схемы', 'схем'))}"
            for u in undescribed
        ],
    )
    add(
        "Пользователи внутри системы",
        [f"{p['node_name']} внутри {p['parent_name']}" for p in persons_inside],
    )
    unknown = _unknown_alert_blocks(data, known)
    blocks.extend(block for block, _ in unknown)

    if not blocks:
        return "Рекомендаций нет. Схема описана полностью."

    # Общий счётчик — как бабл панели: изолированные группы дают не число групп, а
    # число НЕДОСТАЮЩИХ связей (групп − 1), остальные классы — по записи.
    total = (
        len(code_changes) + len(disconnected) + len(intermediate) + len(descendant)
        + max(0, len(isolated) - 1)
        + len(container_own) + len(component_facts) + len(data_refs) + len(channel_refs) + len(config_refs)
        + len(broker_edges) + len(dangling) + len(orphan_legs) + len(unbound)
        + len(unlinked) + len(undescribed) + len(persons_inside)
        + sum(count for _, count in unknown)
    )
    head = f"Рекомендаций: {total}"
    return head + "\n\n" + "\n\n".join(blocks)


# Вид схемы логики словарём — те же слова, что в списке схем на странице объекта
# (KIND_LABEL из frontend/src/components/docsList.ts). Неизвестный вид печатается
# как есть: молча подменять незнакомое слово хуже, чем показать сырое.
KIND_WORD = {"operation": "операция", "worker": "воркер"}

# Капы против раздувания контекста: карточку читает модель, и перечень на две
# сотни строк она оплачивает целиком. Верхняя граница — по записям семьи и по
# членам одной записи (колонки таблицы, поля канала); остаток называется числом.
FACT_ROWS_CAP = 40
FACT_MEMBERS_CAP = 20


def _capped(lines: list[str], cap: int, forms: tuple[str, str, str]) -> list[str]:
    """Список с хвостом «и ещё N»: обрезать молча — значит соврать о полноте."""
    if len(lines) <= cap:
        return lines
    rest = len(lines) - cap
    return [*lines[:cap], f"и ещё {rest} {_plural(rest, forms)}"]


def docs(
    items: list[dict[str, Any]],
    *,
    described: dict[str, bool],
    usage: list[dict[str, Any]],
) -> tuple[str, list[str]]:
    """Схемы логики узла: вид словарём, метка заглушки, участие в процессах.

    described приходит из МЕТЫ узла (NodeDocMeta.described — производное поле,
    считается в БД по непустому телу): по content судить нельзя, «пусто» там —
    результат SQL-trim, а не текста.

    Возвращает (заголовок, строки): «описано N из M» дописывается в заголовок
    только когда заглушки есть — иначе это шум в каждой карточке.
    """
    if not items:
        return "СХЕМЫ ЛОГИКИ:", ["  (нет)"]

    by_doc: dict[str, list[dict[str, Any]]] = {}
    for row in usage:
        by_doc.setdefault(str(row.get("doc_id")), []).append(row)

    lines: list[str] = []
    stubs = 0
    for d in items:
        doc_id = str(d["id"])
        kind = str(d.get("kind", "?"))
        head = KIND_WORD.get(kind, kind)
        if d.get("operation"):
            head += f" · {d['operation']}"
        marks: list[str] = []
        if described.get(doc_id) is False:
            stubs += 1
            marks.append("не описана")
        rows = by_doc.get(doc_id, [])
        if rows:
            where = ", ".join(str(r.get("process_name", "?")) for r in rows)
            n = len(rows)
            marks.append(f"в {n} {_plural(n, ('процессе', 'процессах', 'процессах'))}: {where}")
        tail = f" · {'; '.join(marks)}" if marks else ""
        lines.append(f"  • {d['name']} ({head}){tail}  id={doc_id}")

    title = "СХЕМЫ ЛОГИКИ:"
    if stubs:
        title = f"СХЕМЫ ЛОГИКИ (описано {len(items) - stubs} из {len(items)}):"
    return title, lines


# ── Бизнес-процессы ──────────────────────────────────────────────────────────
# Тип шага словами. kind — ПРОИЗВОДНЫЙ (schemas/process.py): forward — обычный
# вызов, о нём говорить нечего, поэтому в словаре его нет.
STEP_KIND_WORD = {
    "return": "ответ",
    "async": "асинхронно",
    "self": "самосообщение",
}
# Чем сломан шаг — теми же словами, что чип на диаграмме (nodeTerms.STEP_BROKEN_LABEL):
# связь не выбрана из нескольких подходящих, подходящей связи нет, канал стал
# асинхронным и ответа у него не бывает. edge_deleted — версии до 2026-12.
STEP_BROKEN_WORD = {
    "not_chosen": "связь не выбрана",
    "no_edge": "связи нет",
    "edge_deleted": "связи нет",
    "leg_gone": "связь без ответа",
}


def process_list(items: list[dict[str, Any]]) -> str:
    """Список процессов. Поля — ровно те, что отдаёт ProcessListItem: имени
    участников в нём НЕТ, и печатать «участников ?» вместо честного «шагов N»
    значит выдавать пробел контракта за свойство процесса."""
    lines: list[str] = []
    for p in items:
        scope = p.get("scope_name") or "весь проект"
        n = int(p.get("message_count", 0) or 0)
        lines.append(
            f"• {p.get('name', '?')} · область: {scope}, "
            f"шагов {n}  id={p.get('id', '?')}"
        )
    return "\n".join(lines)


def node_processes(items: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """Где объект участвует. Вопрос про ОБЪЕКТ, а не про его схемы: участником
    процесса узел бывает и без единой схемы логики, поэтому раздел не выводится
    из обратного индекса доков в карточке."""
    lines = [
        f"  • {p.get('name', '?')} · шагов {int(p.get('message_count', 0) or 0)}"
        f"  id={p.get('id', '?')}"
        for p in items
    ]
    return f"УЧАСТВУЕТ В ПРОЦЕССАХ ({len(items)}):", lines


def _step_binding(m: dict[str, Any]) -> str:
    """Хвост привязки шага к схеме логики — адрес его документации.

    Путь узла обязателен рядом с именем: одноимённые схемы живут у разных
    объектов, и «схема „POST /orders“» без адреса неразличима."""
    if not m.get("doc_id"):
        return " · схема не привязана"
    where = f" ({m['doc_node_path']})" if m.get("doc_node_path") else ""
    return f" → схема «{m.get('doc_name', '?')}»{where}"


def _edge_words(source: str, target: str, label: str | None, technology: str | None) -> str:
    """Связь словами: подпись, технология и концы, как нарисована в схеме."""
    head = f"«{label}»" if label else "без подписи"
    tech = f" · {technology}" if technology else ""
    return f"{head}{tech} ({source} → {target})"


def _step_edge(m: dict[str, Any]) -> str:
    """Связь шага, когда подходящих несколько: какая выбрана либо чем выбрать.
    У шага с единственной подходящей связью это шум: он встаёт на неё сам."""
    count = int(m.get("edge_candidates") or 0)
    if count < 2 and m.get("edge_id"):
        return ""
    if m.get("edge_id") and m.get("edge_source_path") and m.get("edge_target_path"):
        words = _edge_words(
            str(m["edge_source_path"]), str(m["edge_target_path"]), m.get("edge_label"), None
        )
        return f"связь {words}"
    if m.get("invalid_reason") == "not_chosen":
        return f"подходящих связей {count}: выбрать archmap_step_docs → archmap_bind_step с edge_id"
    return ""


def process_detail(detail: dict[str, Any]) -> str:
    """Процесс: участники, шаги с привязками, фрагменты одной строкой.

    ⚠️ Концы шага — УЧАСТНИКИ (from_participant_id / to_participant_id), а не
    узлы: у непривязанного участника узла нет вовсе. Ключевать участников по
    node_id — тот самый класс «сводка читает поля, которых нет»: у половины
    процессов концы печатались бы как «?».
    """
    parts = sorted(detail.get("participants", []), key=lambda p: p.get("order", 0))
    by_part = {str(p["id"]): p for p in parts}

    scope = detail.get("scope_name") or "весь проект"
    out = [f"Область: {scope}", "", "УЧАСТНИКИ:"]
    if not parts:
        out.append("  (нет)")
    for p in parts:
        marks = [str(p[k]) for k in ("role",) if p.get(k)]
        if p.get("is_external"):
            marks.append("внешний")
        if not p.get("node_id"):
            marks.append("не привязан к объекту")
        tail = f" · {', '.join(marks)}" if marks else ""
        out.append(f"  {p.get('order', '?')}. {p.get('name', '?')}{tail}")

    out.append("")
    out.append("ШАГИ:")
    messages = sorted(detail.get("messages", []), key=lambda m: m.get("order", 0))
    if not messages:
        out.append("  (нет)")
    for m in messages:
        src = by_part.get(str(m.get("from_participant_id")), {}).get("name", "?")
        dst = by_part.get(str(m.get("to_participant_id")), {}).get("name", "?")
        marks = []
        word = STEP_KIND_WORD.get(str(m.get("kind")))
        if word:
            marks.append(word)
        if m.get("technology"):
            marks.append(str(m["technology"]))
        if not m.get("valid", True):
            marks.append(
                "⚠ " + STEP_BROKEN_WORD.get(str(m.get("invalid_reason")), "шаг сломан")
            )
        chosen = _step_edge(m)
        if chosen:
            marks.append(chosen)
        tail = " · " + " · ".join(marks) if marks else ""
        # id и version печатаются ВСЕГДА: это вход archmap_bind_step (CAS), и
        # без версии агенту пришлось бы перечитывать процесс ради одного числа.
        out.append(
            f"  {m.get('order', '?')}. {src} → {dst}: {m.get('caption') or '—'}"
            f"{tail}{_step_binding(m)}  id={m.get('id', '?')} version={m.get('version', '?')}"
        )

    fragments = sorted(detail.get("fragments", []), key=lambda f: f.get("from_order", 0))
    if fragments:
        out.append("")
        out.append("ФРАГМЕНТЫ:")
        for f in fragments:
            guard = f" «{f['guard']}»" if f.get("guard") else ""
            branches = f.get("branches") or []
            extra = (
                f", ветвей ещё {len(branches)}" if branches else ""
            )
            out.append(
                f"  {f.get('kind', '?')} шаги {f.get('from_order', '?')}–"
                f"{f.get('to_order', '?')}{guard}{extra}"
            )
    return "\n".join(out)


# Каталог схем шага бывает широким (поддеревья ОБОИХ участников): кап тот же
# приём, что у семей фактов — обрезать молча значит соврать о полноте.
DOC_CATALOG_CAP = 80


def step_docs(data: dict[str, Any]) -> str:
    """Каталог «чем можно задокументировать шаг» (MessageDocCatalog).

    Порядок бэкенда НЕ пересортировываем: он и есть подсказка — схемы владельца
    шага (конец ребра, несущий логику) идут первыми, и пометка «исполнитель»
    называет ровно их.
    """
    docs_ = data.get("docs") or []
    if not docs_:
        return (
            "Подходящих схем логики нет: ни у участников шага, ни у их потомков не "
            "заведено ни одной. Сначала опишите логику инструментами archmap_docs_prompt "
            "и archmap_docs_apply."
        )
    owner = str(data.get("default_node_id") or "")
    lines: list[str] = []
    for d in docs_:
        kind = str(d.get("kind", "?"))
        head = KIND_WORD.get(kind, kind)
        if d.get("operation"):
            head += f" · {d['operation']}"
        marks: list[str] = []
        if owner and str(d.get("node_id")) == owner:
            marks.append("исполнитель")
        if d.get("described") is False:
            marks.append("не описана")
        tail = f" [{', '.join(marks)}]" if marks else ""
        lines.append(
            f"  • {d.get('name', '?')} ({head}) · {d.get('node_path', '?')}{tail}"
            f"  id={d.get('id', '?')}"
        )
    head_line = f"ПОДХОДЯЩИЕ СХЕМЫ ЛОГИКИ ({len(docs_)}):"
    body = _capped(lines, DOC_CATALOG_CAP, ("схема", "схемы", "схем"))
    return head_line + "\n" + "\n".join(body)


# Связей на выбор у шага немного (между парой участников), кап — страховка от
# враждебной схемы, обрезка видна хвостом.
EDGE_CHOICE_CAP = 40


def step_edges(edges: list[dict[str, Any]] | None) -> str:
    """Связи, на которые можно поставить шаг (StepEdgeOut). None — сервер их не отдал
    (версия до 2026-12): каталог схем при этом показан, а выбор связи недоступен."""
    if edges is None:
        return "Связи на выбор сервер не отдал: выбор связи шагу появился в ArchMap 2026-12."
    if not edges:
        return (
            "ПОДХОДЯЩИХ СВЯЗЕЙ НЕТ: в схеме нет связи в сторону шага между его участниками "
            "и их вложенными объектами (у шага внутри участника связь не нужна)."
        )
    lines = [
        f"  • {_edge_words(str(e.get('source_path')), str(e.get('target_path')), e.get('label'), e.get('technology'))}"
        f"  edge_id={e.get('edge_id', '?')}"
        for e in edges
    ]
    if len(edges) == 1:
        head = "ПОДХОДЯЩАЯ СВЯЗЬ (одна, шаг встаёт на неё сам):"
    else:
        head = f"ПОДХОДЯЩИЕ СВЯЗИ ({len(edges)}), выбор — archmap_bind_step с edge_id:"
    return head + "\n" + "\n".join(_capped(lines, EDGE_CHOICE_CAP, ("связь", "связи", "связей")))


def step_bound(m: dict[str, Any]) -> str:
    """Итог привязки: новое состояние шага и НОВАЯ версия — следующая правка идёт
    от неё, иначе CAS вернёт 409 на ровном месте."""
    broken = (
        " · ⚠ " + STEP_BROKEN_WORD.get(str(m.get("invalid_reason")), "шаг сломан")
        if not m.get("valid", True)
        else ""
    )
    chosen = _step_edge(m)
    return (
        f"Шаг {m.get('order', '?')} «{m.get('caption') or '—'}»{broken}"
        + (f" · {chosen}" if chosen else "")
        + f"{_step_binding(m)}  id={m.get('id', '?')} version={m.get('version', '?')}"
    )


def db_tables(items: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """Структура БД: таблица одной строкой, колонки — «имя тип» с флагами PK/NOT
    NULL (те же пометки, что в разделе «Структура» на странице объекта)."""
    if not items:
        return "СТРУКТУРА БД:", ["  (не описана)"]
    lines: list[str] = []
    for t in items:
        name = f"{t['schema_name']}.{t['name']}" if t.get("schema_name") else str(t["name"])
        cols: list[str] = []
        for c in sorted(t.get("columns", []), key=lambda c: c.get("order", 0)):
            bits = [str(c["name"])]
            if c.get("type"):
                bits.append(str(c["type"]))
            if c.get("is_primary_key"):
                bits.append("PK")
            if c.get("nullable") is False:
                bits.append("NOT NULL")
            cols.append(" ".join(bits))
        shown = _capped(cols, FACT_MEMBERS_CAP, ("колонка", "колонки", "колонок"))
        lines.append(f"  • {name}: " + (", ".join(shown) if shown else "(колонок нет)"))
    n = len(items)
    title = f"СТРУКТУРА БД ({n} {_plural(n, ('таблица', 'таблицы', 'таблиц'))}):"
    return title, _capped(lines, FACT_ROWS_CAP, ("таблица", "таблицы", "таблиц"))


def broker_channels(items: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """Каналы брокера: имя, свойства доставки в скобках, поля сообщения."""
    if not items:
        return "КАНАЛЫ:", ["  (не описаны)"]
    lines: list[str] = []
    for ch in items:
        name = f"{ch['group_name']}/{ch['name']}" if ch.get("group_name") else str(ch["name"])
        meta = [str(ch["kind"])] if ch.get("kind") else []
        if ch.get("partition_key"):
            meta.append(f"ключ: {ch['partition_key']}")
        if ch.get("delivery"):
            meta.append(str(ch["delivery"]))
        if ch.get("retention"):
            meta.append(f"retention: {ch['retention']}")
        head = f"{name} [{', '.join(meta)}]" if meta else name
        fields: list[str] = []
        for f in sorted(ch.get("fields", []), key=lambda f: f.get("order", 0)):
            bits = [str(f["name"])]
            if f.get("type"):
                bits.append(str(f["type"]))
            if f.get("required"):
                bits.append("обяз.")
            fields.append(" ".join(bits))
        shown = _capped(fields, FACT_MEMBERS_CAP, ("поле", "поля", "полей"))
        lines.append(f"  • {head}: " + (", ".join(shown) if shown else "(полей нет)"))
    n = len(items)
    title = f"КАНАЛЫ ({n} {_plural(n, ('канал', 'канала', 'каналов'))}):"
    return title, _capped(lines, FACT_ROWS_CAP, ("канал", "канала", "каналов"))


def config_params(items: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """Конфигурация сервиса: имя, тип, обязательность, дефолт ИЗ КОДА и «что
    переключает». Значений сред здесь нет и быть не может (§2.5 плана семьи)."""
    if not items:
        return "КОНФИГУРАЦИЯ:", ["  (не описана)"]
    lines: list[str] = []
    for p in items:
        bits: list[str] = []
        if p.get("value_type"):
            bits.append(str(p["value_type"]))
        bits.append("обяз." if p.get("required") else "необяз.")
        if p.get("default_value"):
            bits.append(f"по умолчанию «{p['default_value']}»")
        desc = f": {p['description']}" if p.get("description") else ""
        lines.append(f"  • {p['name']} ({', '.join(bits)}){desc}")
    n = len(items)
    title = f"КОНФИГУРАЦИЯ ({n} {_plural(n, ('параметр', 'параметра', 'параметров'))}):"
    return title, _capped(lines, FACT_ROWS_CAP, ("параметр", "параметра", "параметров"))


# Группы превью разведки: порядок и ЗАГОЛОВКИ — дословно из окна ReconAgentModal
# (GROUPS), потому что агент и человек смотрят на один и тот же отчёт. Пояснение
# у двух групп — там, где действие не читается из заголовка: «уже описаны» и
# «не найдено в коде» обе выглядят как повод что-то сделать, а делать нечего.
# Четвёртый элемент — короткая подпись для строки счётчиков: заголовок группы
# («Есть в документации, но не найдено в коде») в перечислении не читается.
RECON_GROUPS: tuple[tuple[str, str, str, str], ...] = (
    ("create", "Создадим заглушки", "", "создадим заглушек"),
    ("unchanged", "Заглушки уже есть", "", "заглушки уже есть"),
    (
        "described",
        "Уже описаны, их не тронем",
        "повторный сбор перечня не затирает работу",
        "уже описано",
    ),
    (
        "vanished",
        "Есть в документации, но не найдено в коде",
        "ничего не удаляем, это только показ расхождения",
        "не найдено в коде",
    ),
)

# Кап строк одной группы разведки. Перечень монолита — сотни точек входа (Zulip:
# 201), и вываливать их целиком в контекст незачем: агенту нужны числа и образцы,
# а полный список он и так держит в файле, который сам же и составил.
RECON_GROUP_CAP = 80


def recon_report(data: dict[str, Any], *, applied: bool) -> str:
    """Отчёт разведки: счётчики по действиям, затем группы строк, затем проблемы.

    Форма общая у превью и применения (её различает applied) — как у отчёта
    дозаливки: разница только в хвосте «ничего не записано» и в том, что после
    применения печатается число созданных заглушек.
    """
    items = [i for i in (data.get("items") or []) if isinstance(i, dict)]
    by_action: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        by_action.setdefault(str(it.get("action")), []).append(it)

    out: list[str] = []
    node_path = str(data.get("node_path") or "")
    if node_path:
        out.append(f"Объект: {node_path}")
    # После записи «создадим» — ложь: то же поле отчёта описывает уже сделанное.
    # Переименовывается ровно одна группа, три остальных читаются в обоих временах.
    def words(action: str, title: str, short: str) -> tuple[str, str]:
        if applied and action == "create":
            return "Заглушки созданы", "создано заглушек"
        return title, short

    counts = [
        f"{words(action, title, short)[1]} {len(by_action.get(action, []))}"
        for action, title, _note, short in RECON_GROUPS
        # После записи созданное называет отдельная строка ЧИСЛОМ СЕРВЕРА — в
        # счётчике оно было бы вторым, слегка другим ответом на тот же вопрос.
        if by_action.get(action) and not (applied and action == "create")
    ]
    if applied:
        out.append(f"Создано заглушек: {data.get('created', 0)}")
    if counts:
        out.append("Остальное: " if applied else "Итог: ")
        out[-1] += ", ".join(counts)
    elif not applied:
        out.append("Итог: перечень пуст")

    for action, title, note, _short in RECON_GROUPS:
        rows = by_action.get(action) or []
        if not rows:
            continue
        out.append("")
        out.append(f"{words(action, title, _short)[0]} ({len(rows)}):")
        if note:  # пояснение отдельной строкой: в заголовке два тире не читаются
            out.append(f"  ({note})")
        lines = []
        for it in rows:
            kind = str(it.get("kind", "?"))
            # doc_name приходит, только когда имя существующей схемы отличается от
            # строки перечня: «POST /messages» бывает описан схемой «Отправка
            # сообщения», и агент обязан видеть, ЧТО именно закрыло операцию.
            tail = f" → {it['doc_name']}" if it.get("doc_name") else ""
            lines.append(f"  • {it.get('name', '?')} ({KIND_WORD.get(kind, kind)}){tail}")
        out.extend(_capped(lines, RECON_GROUP_CAP, ("строка", "строки", "строк")))

    out.extend(problems(data))
    if not applied:
        out.append("\nНичего не записано. Для записи вызовите archmap_recon_apply.")
    return "\n".join(out)


def problems(data: dict[str, Any]) -> list[str]:
    """Ошибки и предупреждения отчёта — общий хвост всех сводок записи.

    Ошибки и предупреждения РАЗДЕЛЕНЫ: при errors бэкенд не пишет ничего вовсе, а
    warnings записи не мешают — свалить их в одну кучу значит заставить агента
    гадать, сорвалась заливка или нет.
    """
    out: list[str] = []
    for key, title in (("errors", "Проблемы"), ("warnings", "Предупреждения")):
        rows = data.get(key) or []
        if rows:
            out.append("")
            out.append(f"{title} ({len(rows)}):")
            out.extend("  • " + str(r) for r in rows)
    return out


# Слова действий — дословно из ACTION_LABEL окон дозаливки
# (frontend/src/components/docsImport/agentModalShared.ts). «fill» здесь отдельным
# словом не случайно: заполнение ЗАГЛУШКИ разведки безопасно, а настоящая
# перезапись — нет, и путать их нельзя ни человеку, ни агенту.
ACTION_WORD = {
    "create": "новая",
    "fill": "заполнит заглушку",
    "overwrite": "перезапись",
    "skip": "пропуск (занято)",
    "unchanged": "без изменений",
}


# Пустая запись — самый частый брак пакета: агент назвал таблицу, но колонки
# растерял. Окна помечают такую строку красным, и агенту знать это важнее, чем
# человеку: чинить пакет ему.
EMPTY_MARK = " ⚠ проверьте файл"


def _fact_table(item: dict[str, Any]) -> str:
    name = f"{item['schema_name']}.{item['name']}" if item.get("schema_name") else str(item["name"])
    n = int(item.get("columns", 0) or 0)
    return f"{name} · колонок {n}" + (EMPTY_MARK if n == 0 else "")


def _fact_channel(item: dict[str, Any]) -> str:
    name = f"{item['group_name']}/{item['name']}" if item.get("group_name") else str(item["name"])
    n = int(item.get("fields", 0) or 0)
    return f"{name} · полей {n}" + (EMPTY_MARK if n == 0 else "")


def _fact_param(item: dict[str, Any]) -> str:
    bits = [str(item["value_type"])] if item.get("value_type") else []
    bits.append("обяз." if item.get("required") else "необяз.")
    return f"{item['name']} ({', '.join(bits)})"


# Три семьи табличных фактов одной таблицей: ключ списка в отчёте, как рисуется
# строка, как называются записи и какие счётчики записи печатать. Инструменты у
# семей общие (решение 1 плана эпика) — значит и сводка обязана быть одной формы,
# иначе агент читает три разных отчёта об одном и том же действии.
FACT_FAMILIES: dict[str, dict[str, Any]] = {
    "tables": {
        "items_key": "tables",
        "row": _fact_table,
        "title": "ТАБЛИЦЫ",
        "forms": ("таблица", "таблицы", "таблиц"),
        "written": (("tables_written", "таблиц"), ("columns_written", "колонок")),
    },
    "channels": {
        "items_key": "channels",
        "row": _fact_channel,
        "title": "КАНАЛЫ",
        "forms": ("канал", "канала", "каналов"),
        "written": (("channels_written", "каналов"), ("fields_written", "полей")),
    },
    "config": {
        "items_key": "params",
        "row": _fact_param,
        "title": "ПАРАМЕТРЫ",
        "forms": ("параметр", "параметра", "параметров"),
        "written": (("params_written", "параметров"),),
    },
}

# Кап строк сводки семьи: у крупной БД сотни таблиц, и агенту нужны числа и
# образцы, а не полный дамп его же собственного пакета.
FACT_REPORT_CAP = 80


def facts_report(data: dict[str, Any], family: str, *, applied: bool) -> str:
    """Сводка дозаливки одной семьи фактов — общая форма для всех трёх.

    Счётчики: сколько записей приехало и сколько из них новых (то же, что окно
    показывает строкой «Таблиц: N (новых K)»), а после записи — числа СЕРВЕРА о
    том, что он действительно записал.
    """
    spec = FACT_FAMILIES[family]
    items = [i for i in (data.get(spec["items_key"]) or []) if isinstance(i, dict)]

    n = len(items)
    head = f"{spec['title']}: {n} {_plural(n, spec['forms'])}"
    new = sum(1 for i in items if i.get("action") == "create")
    if new:
        head += f" (новых {new})"
    out = [head]
    # Файлы, собранные сборщиком фактов: описаний у записей нет, их дописывает агент.
    out.extend(str(s) for s in (data.get("scanner") or []))
    if applied:
        out.append(
            "Записано: "
            + ", ".join(f"{word} {data.get(key, 0)}" for key, word in spec["written"])
        )

    lines = []
    for it in items:
        action = str(it.get("action", "?"))
        # Путь объекта в каждой строке, а не общей шапкой: один пакет описывает
        # РАЗНЫЕ объекты (у монолита несколько БД), и без адреса строка безымянна.
        lines.append(
            f"  {ACTION_WORD.get(action, action)}: «{it.get('node_path', '?')}» · {spec['row'](it)}"
        )
    if lines:
        out.append("")
        out.extend(_capped(lines, FACT_REPORT_CAP, spec["forms"]))

    out.extend(problems(data))
    if not applied:
        out.append("\nНичего не записано. Для записи вызовите archmap_facts_apply.")
    return "\n".join(out)


def docs_report(data: dict[str, Any], *, applied: bool) -> str:
    """Сводка дозаливки схем логики и OpenAPI-спек.

    ⚠ Читает `logic` и `specs` — ровно те поля, что отдаёт DocsImportReport. Прежняя
    версия спрашивала `items`/`status`, которых в отчёте нет вовсе, и печатала
    ПУСТОЙ ПЛАН на валидный пакет: агент видел «ничего не приедет» и всё равно шёл
    применять вслепую (найдено живой проверкой Ф2). Форма отчёта — единственный
    судья таких полей, поэтому фикстуры тестов валидируются ею.
    """
    logic = [i for i in (data.get("logic") or []) if isinstance(i, dict)]
    specs = [i for i in (data.get("specs") or []) if isinstance(i, dict)]

    out: list[str] = []
    if applied:
        out.append(
            f"Применено: схем создано {data.get('created_docs', 0)}, "
            f"заполнено заглушек {data.get('filled_docs', 0)}, "
            f"перезаписано {data.get('updated_docs', 0)}, "
            f"спецификаций {data.get('specs_written', 0)}"
        )

    if logic:
        n = len(logic)
        counts = ", ".join(
            f"{ACTION_WORD.get(a, a)} {sum(1 for i in logic if i.get('action') == a)}"
            for a in ACTION_WORD
            if any(i.get("action") == a for i in logic)
        )
        out.append("")
        out.append(f"СХЕМЫ ЛОГИКИ: {n} ({counts})")
        lines = []
        for it in logic:
            kind = str(it.get("kind", "?"))
            head = f"{it.get('name', '?')} ({KIND_WORD.get(kind, kind)}"
            head += f" · {it['operation']})" if it.get("operation") else ")"
            action = str(it.get("action", "?"))
            lines.append(
                f"  {ACTION_WORD.get(action, action)}: «{it.get('node_path', '?')}» · {head}"
            )
        out.extend(_capped(lines, FACT_REPORT_CAP, ("схема", "схемы", "схем")))

    if specs:
        out.append("")
        out.append(f"OPENAPI-СПЕЦИФИКАЦИИ: {len(specs)}")
        lines = []
        for it in specs:
            bits = [str(it.get("source", "?"))]
            if it.get("oas_version"):
                bits.append(f"OAS {it['oas_version']}")
            # «Синтезирована из кода» — не мелочь: такую спеку человек обязан
            # посмотреть глазами, и окно помечает её тем же словом.
            if it.get("origin"):
                bits.append(str(it["origin"]))
            if not it.get("valid_yaml", True):
                bits.append("невалидный YAML")
            elif not it.get("looks_openapi", True):
                bits.append("не похожа на OpenAPI")
            action = str(it.get("action", "?"))
            lines.append(
                f"  {ACTION_WORD.get(action, action)}: «{it.get('node_path', '?')}» · "
                + " · ".join(bits)
            )
        out.extend(_capped(lines, FACT_REPORT_CAP, ("спецификация", "спецификации", "спецификаций")))

    conflicts = data.get("conflicts") or []
    if conflicts:
        out.append("")
        out.append(f"Конфликты файлов ({len(conflicts)}, оставлен первый файл):")
        out.extend("  • " + str(c) for c in conflicts)

    out.extend(problems(data))
    if not logic and not specs and not data.get("errors"):
        out.append("")
        out.append("Пакет ничего не принёс: ни схем логики, ни спецификаций не распознано.")
    if not applied:
        out.append("\nНичего не записано. Для записи вызовите archmap_docs_apply.")
    return "\n".join(out).lstrip("\n")


# ── Архив проекта ────────────────────────────────────────────────────────────

# Категории манифеста архива (backend/app/archive_export.py, ключ contents) —
# порядок и слова те же, что в самом архиве, чтобы агент и человек, открывший zip,
# называли его состав одинаково.
ARCHIVE_CATEGORIES: list[tuple[str, str]] = [
    ("c4", "схема C4"),
    ("docs", "схемы логики"),
    ("specs", "спецификации OpenAPI"),
    ("db", "структура БД"),
    ("channels", "каналы брокеров"),
    ("config", "конфигурация"),
    ("processes", "бизнес-процессы"),
]


def _dict(value: Any) -> dict[str, Any]:
    """Ветка манифеста словарём — или пустой словарь. Манифест приезжает из файла
    на диске: чужой архив может оказаться каким угодно, а падать стектрейсом на
    кривом zip-е инструменту нельзя."""
    return dict(value) if isinstance(value, dict) else {}


def archive_summary(manifest: dict[str, Any], *, files: int, size: int, path: str) -> str:
    """Сводка выгруженного архива: что внутри и куда лёг файл.

    СОДЕРЖИМОГО файлов тут нет намеренно: архив — бэкап на диске, а не материал
    для чтения моделью (полный дамп знания проекта в контекст — тот самый шум,
    ради борьбы с которым сделан весь render). Истинное имя проекта берём из
    манифеста: в заголовке HTTP оно ASCII-огрызок.
    """
    project = _dict(manifest.get("project"))
    name = str(project.get("name") or "без имени")
    out = [f"Архив проекта «{name}» сохранён: {path}"]
    if project.get("description"):
        out.append(f"Описание: {project['description']}")
    fmt = manifest.get("archmap-archive")
    out.append(
        f"Формат archmap-archive: {fmt if fmt is not None else '?'}; "
        f"файлов {files}; размер {size / 1024:.1f} КБ."
    )

    contents = _dict(manifest.get("contents"))
    rows: list[str] = []
    for key, title in ARCHIVE_CATEGORIES:
        value = contents.get(key)
        if value is None:
            continue
        count = len(value) if isinstance(value, list) else 1
        rows.append(f"  • {title}: {count}")
    # Категория, которой ещё не знает этот рендер, — лучше показать сырым ключом,
    # чем молча потерять: архив обгоняет MCP-сервер (ровно это и лечит эпик).
    for key in contents:
        if key not in {k for k, _ in ARCHIVE_CATEGORIES}:
            value = contents[key]
            rows.append(f"  • {key}: {len(value) if isinstance(value, list) else 1}")
    if rows:
        out.append("Состав:")
        out.extend(rows)
    else:
        out.append("Состав: пусто, в проекте нечего архивировать.")
    return "\n".join(out)


# ── Перенос документации и сбор с компонентов (Р19 эпика элементов) ───────────
#
# Получателей и их флаги считает сервер (app/facts_transfer): здесь только слова — те же,
# что в окнах «Перенести документацию» и «Собрать с компонентов». Перечни с node_id и
# doc_id: агент передаёт их в применение.

TRANSFER_CAP = 40  # получателей и компонентов в перечне: дальше — счётчиком
# Что не на месте у объекта по его элементу — первая строка-подсказка превью переноса.
TRANSFER_HINT = {
    "system": (
        "У системы своей документации нет: схемы логики отдают компонентам и объектам без "
        "вложенных, а спецификацию и конфигурацию контейнерам."
    ),
    "container": (
        "У контейнера с компонентами переносят только схемы логики: их можно перенести "
        "компонентам, а спецификация и конфигурация у контейнера свои."
    ),
    "component": (
        "Схемы логики составного компонента отдают его вложенным компонентам; спецификацию "
        "и конфигурацию компонента собирают в контейнер (archmap_collect_facts_preview)."
    ),
}


def _yes(flag: object) -> str:
    return "да" if flag else "нет"


def _receiver_line(r: dict[str, Any]) -> str:
    """Получатель: путь от объекта, элемент и что примет; своя спецификация — пометкой
    (спецификацию ему не перенести, сервер откажет)."""
    takes: list[str] = []
    if r.get("takes_docs"):
        takes.append("схемы логики")
    if r.get("takes_process_facts"):
        takes.append(
            "спецификация и конфигурация" + (" (своя спецификация уже есть)" if r.get("has_spec") else "")
        )
    word = ELEMENT_WORD.get(str(r.get("element_effective")), "объект")
    return f"  • {r.get('path')} [{word}] · {'; '.join(takes)}  node_id={r.get('node_id')}"


def transfer_preview(data: dict[str, Any]) -> str:
    """Превью «Перенести документацию» (TransferDocsPreview): своё у объекта, получатели
    с пометками, кто не принимает ничего, и как применить."""
    element = data.get("element_effective")
    word = ELEMENT_WORD.get(str(element), "объект")
    out = [f"Объект «{data.get('name')}» — {word}. node_id={data.get('node_id')}"]
    docs = list(data.get("docs") or [])
    params = int(data.get("params") or 0)
    if not docs and not data.get("has_spec") and not params:
        out.append("Переносить нечего: своей документации у объекта нет.")
        return "\n".join(out)
    hint = TRANSFER_HINT.get(str(element))
    if hint:
        out.append(hint)
    out += ["", "СВОЁ:"]
    if docs:
        out.append(f"  Схемы логики ({len(docs)}):")
        for d in docs:
            bits = [KIND_WORD.get(str(d.get("kind")), str(d.get("kind") or ""))]
            if d.get("operation"):
                bits.append(str(d["operation"]))
            out.append(f"    • {d.get('name')} [{', '.join(b for b in bits if b)}]  doc_id={d.get('doc_id')}")
    else:
        out.append("  Схем логики нет")
    out.append(f"  Спецификация: {'есть' if data.get('has_spec') else 'нет'}")
    out.append(f"  Параметров конфигурации: {params}")

    receivers = list(data.get("receivers") or [])
    takers = [r for r in receivers if r.get("takes_docs") or r.get("takes_process_facts")]
    others = [str(r.get("path")) for r in receivers if r not in takers]
    out += ["", "КОМУ МОЖНО ОТДАТЬ (путь от объекта):"]
    if takers:
        out.extend(_capped([_receiver_line(r) for r in takers], TRANSFER_CAP, ("получатель", "получателя", "получателей")))
    else:
        out.append("  нет: внутри нет ни компонентов, ни объектов без вложенных, ни контейнеров")
    if others:
        shown = ", ".join(others[:TRANSFER_CAP]) + (f" и ещё {len(others) - TRANSFER_CAP}" if len(others) > TRANSFER_CAP else "")
        out.append(f"Не принимают ничего: {shown}.")
    out.append(
        "\nНичего не записано. Для переноса вызовите archmap_transfer_docs_apply: в docs "
        '{"<doc_id схемы>": "<node_id получателя со схемами логики>"}, в spec_to и params_to '
        "node_id получателя со спецификацией и конфигурацией."
    )
    return "\n".join(out)


def transfer_result(data: dict[str, Any]) -> str:
    """Отчёт переноса (DistributeDocsOut)."""
    return (
        f"Переехало: схем логики {data.get('moved_docs', 0)}, спецификация: "
        f"{_yes(data.get('spec_moved'))}, параметров конфигурации {data.get('moved_params', 0)}."
    )


def _dropped_params(data: dict[str, Any], container_id: str) -> dict[str, int]:
    """Сколько параметров каждого компонента сбор отбросит: одноимённые с записью
    контейнера (container_keeps)."""
    out: dict[str, int] = {}
    for cl in data.get("param_clashes") or []:
        if not cl.get("container_keeps"):
            continue
        for c in cl.get("candidates") or []:
            node_id = str(c.get("node_id"))
            if node_id != container_id:
                out[node_id] = out.get(node_id, 0) + 1
    return out


def _component_facts(c: dict[str, Any], dropped: int = 0) -> str:
    """Что у компонента собирается, словами окна сбора: «2 параметра, спецификация»;
    отбрасываемые названы честно — «1 параметр, будет отброшен», «2 параметра, 1 будет
    отброшен»."""
    n = int(c.get("params") or 0)
    parts: list[str] = []
    if n:
        gone = min(dropped, n)
        verb = _plural(gone, ("будет отброшен", "будут отброшены", "будут отброшены"))
        tail = "" if not gone else f", {verb}" if gone == n else f", {gone} {verb}"
        parts.append(f"{n} {_plural(n, ('параметр', 'параметра', 'параметров'))}{tail}")
    if c.get("has_spec"):
        parts.append("спецификация")
    return ", ".join(parts)


def _names(names: list[str]) -> str:
    """«api», «outbox» и «worker» — перечень имён словами окна сбора."""
    quoted = [f"«{n}»" for n in names]
    return quoted[0] if len(quoted) == 1 else ", ".join(quoted[:-1]) + " и " + quoted[-1]


def _collect_facts(data: dict[str, Any], container_id: str) -> list[str]:
    """Что сбор решает без вопроса по приоритету контейнера — те же строки, что в окне."""
    out: list[str] = []
    for cl in data.get("param_clashes") or []:
        if not cl.get("container_keeps"):
            continue
        others = [str(c.get("node_name")) for c in cl.get("candidates") or [] if str(c.get("node_id")) != container_id]
        whose = f"у компонента «{others[0]}»" if len(others) == 1 else f"у компонентов {_names(others)}"
        out.append(
            f"Параметр «{cl.get('name')}» есть у контейнера, поэтому остаётся его описание, а {whose} "
            "параметр будет отброшен"
        )
    specs = list(data.get("specs") or [])
    holders = [str(s.get("name")) for s in specs if str(s.get("node_id")) != container_id]
    if data.get("container_has_spec") and holders:
        out.append(
            f"У контейнера есть своя спецификация, поэтому спецификация компонента «{holders[0]}» будет отброшена"
            if len(holders) == 1
            else f"У контейнера есть своя спецификация, поэтому спецификации компонентов {_names(holders)} будут отброшены"
        )
    single = next((s for s in specs if str(s.get("node_id")) == str(data.get("single_spec_from"))), None)
    if data.get("single_spec_from") and single is not None:
        out.append(f"Спецификация компонента «{single.get('name')}» переедет контейнеру")
    return out


def _collect_param_question(cl: dict[str, Any]) -> list[str]:
    cands = list(cl.get("candidates") or [])
    name = str(cl.get("name"))
    out = [
        f"  • {_ref(name)}: параметр описан у компонентов {_names([str(c.get('node_name')) for c in cands])}, "
        "а у контейнера его нет. Чьё описание переедет контейнеру:"
    ]
    for c in cands:
        desc = f"«{c['description']}»" if c.get("description") else "без описания"
        out.append(f"      {c.get('node_name')}: {desc}  node_id={c.get('node_id')}")
    out.append(
        f"    Без ответа останется у компонентов. Ответ: param_choices[{_ref(name)}] = node_id; "
        "остальные записи будут отброшены."
    )
    return out


def _collect_spec_question(holders: list[dict[str, Any]]) -> list[str]:
    out = [
        f"  • spec_from: спецификация есть у компонентов {_names([str(h.get('name')) for h in holders])}, "
        "а у контейнера своей нет. Чью считать спецификацией контейнера:"
    ]
    out.extend(f"      {h.get('name')}  node_id={h.get('node_id')}" for h in holders)
    out.append("    Без ответа останутся у компонентов. Ответ: spec_from = node_id; остальные будут отброшены.")
    return out


def collect_preview(data: dict[str, Any], container_id: str) -> str:
    """Превью «Собрать с компонентов» (CollectFactsPreview): компоненты с фактами, что
    решено без вопроса по приоритету контейнера (строки окна) и вопросы краевых случаев
    в формате вопросов разбора ввоза — суть, кандидаты, дефолт без ответа, форма ответа."""
    components = list(data.get("components") or [])
    if not components:
        return "Собирать нечего: у компонентов нет ни параметров конфигурации, ни спецификации."
    dropped = _dropped_params(data, container_id)
    out = [f"Компоненты с конфигурацией или спецификацией ({len(components)}):"]
    out.extend(_capped(
        [
            f"  • {c.get('name')} · {_component_facts(c, dropped.get(str(c.get('node_id')), 0))}"
            f"  node_id={c.get('node_id')}"
            for c in components
        ],
        TRANSFER_CAP, ("компонент", "компонента", "компонентов"),
    ))
    facts = _collect_facts(data, container_id)
    if facts:
        out += ["", "Без вопросов (знание контейнера в приоритете):"]
        out.extend("  • " + f for f in facts)
    asked = [cl for cl in data.get("param_clashes") or [] if not cl.get("container_keeps")]
    holders = [s for s in data.get("specs") or [] if str(s.get("node_id")) != container_id]
    ask_spec = not data.get("container_has_spec") and len(holders) > 1
    total = len(asked) + (1 if ask_spec else 0)
    if total:
        out += [
            "",
            f"Вопросы ({total}): у контейнера своей записи нет, приоритета нет. Ответы передают "
            "в archmap_collect_facts_apply; вопрос без ответа получит дефолт «как сейчас»:",
        ]
        for cl in asked:
            out.extend(_collect_param_question(cl))
        if ask_spec:
            out.extend(_collect_spec_question(holders))
    out.append(
        "\nНичего не записано. Для сбора вызовите archmap_collect_facts_apply"
        + (" (ответы в param_choices и spec_from, оба необязательны)" if total else "")
        + "."
    )
    return "\n".join(out)


def collect_result(data: dict[str, Any]) -> str:
    """Отчёт сбора (CollectFactsOut): собрано, отброшено, осталось у компонентов."""
    out = [
        f"Собрано: параметров {data.get('moved_params', 0)}, спецификация: {_yes(data.get('spec_moved'))}."
    ]
    dropped_params, dropped_specs = int(data.get("dropped_params") or 0), int(data.get("dropped_specs") or 0)
    if dropped_params or dropped_specs:
        out.append(f"Отброшено: параметров {dropped_params}, спецификаций {dropped_specs}.")
    left = [str(n) for n in data.get("left_params") or []]
    left_specs = int(data.get("left_specs") or 0)
    if left or left_specs:
        parts = [f"{'параметр' if len(left) == 1 else 'параметры'} {_names(left)}"] if left else []
        if left_specs:
            parts.append(f"спецификаций {left_specs}")
        out.append(
            f"Осталось у компонентов (вопросы без ответа): {', '.join(parts)}. Их по-прежнему "
            "отмечает archmap_alerts."
        )
    return "\n".join(out)


# ── Единый импорт: N входов, споры содержимого, догрузка к живому ────────────

C4_LIST_CAP = 20  # списки замечаний C4-части
CONFLICT_CAP = 30  # споры содержимого: больше тридцати выбирают не в разговоре

FAMILY_WORD = {
    "doc": "схема логики",
    "spec": "спецификация OpenAPI",
    "table": "таблица",
    "channel": "канал",
    "config": "параметр",
}

# Счётчики единого превью (UnifiedFamilyCountsOut) — «что приедет при дефолтных
# решениях»: те же слова, что в панели ввоза, чтобы агент и человек называли
# приезжающее одинаково.
FAMILY_COUNTS: list[tuple[str, str]] = [
    ("docs", "схем логики"),
    ("specs", "спецификаций"),
    ("tables", "таблиц"),
    ("channels", "каналов"),
    ("params", "параметров"),
    ("processes", "процессов"),
    ("sites", "площадок"),
]


def c4_preview(c4: dict[str, Any], folded: bool = False) -> list[str]:
    """C4-часть превью — общая для старого одно-YAML пути и единого ввоза.

    Модель у них одна (ImportPreviewOut), и второй формат отчёта тут завести
    значило бы, что один и тот же разбор читается по-разному в зависимости от
    того, каким инструментом его позвали.

    folded — сервер прислал остаток слияния (RemainderOut): каждое замечание уже
    стало вопросом разбора или лежит в свёртке «Придётся подправить вручную», и
    сырые строки (общий список и замечания входов) не печатаются — как в окне ввоза,
    иначе одно и то же читалось бы дважды. Конфликты слияния при нескольких входах —
    тоже: спор поля между файлами стал вопросом, окно их при нескольких входах не
    показывает. Ошибки входов печатаются всегда. Сервер без остатка — сырые строки,
    как раньше.
    """
    out = [
        f"Разбор прошёл: объектов {c4.get('node_count', 0)}, "
        f"связей {c4.get('edge_count', 0)}, файлов {c4.get('files', 0)}."
    ]
    if c4.get("roots"):
        out.append("Корни: " + ", ".join(str(r) for r in c4["roots"]))
    if c4.get("merged_count"):
        merged = ", ".join(str(m) for m in (c4.get("merged") or []))
        out.append(f"Склеено из нескольких входов: {c4['merged_count']}" + (f" ({merged})" if merged else ""))
        # ОСНОВАНИЕ каждой склейки: «склеено 7» без «почему» — невидимая магия, а
        # ложная склейка хуже дубля именно тем, что выглядит правильной схемой.
        for m in c4.get("merged_nodes") or []:
            path = str(m.get("path", ""))
            out.append(f"  • {path} · {basis_label(str(m.get('basis')), path)}")
    # Узлы без якоря следующий прогон опознает только по имени внутри контейнера:
    # переименуют — получится дубль. Счётчиком, а не списком: при создании проекта
    # новые ВСЕ узлы, и перечень был бы шумом, а не предупреждением.
    without = int(c4.get("nodes_without_anchor") or 0)
    if without:
        out.append(
            f"Без источника: {without} {_plural(without, ('объект', 'объекта', 'объектов'))}, "
            "они будут опознаваться по имени"
        )
    sections: list[tuple[str, str]] = []
    if not folded:
        sections.append(("warnings", "Предупреждения"))
    if not (folded and int(c4.get("files") or 0) > 1):
        sections.append(("conflicts", "Конфликты слияния"))
    for key, title in sections:
        items = [str(i) for i in (c4.get(key) or [])]
        if items:
            out.append(f"{title} ({len(items)}):")
            out.extend(_capped(["  • " + i for i in items], C4_LIST_CAP, ("штука", "штуки", "штук")))
    if c4.get("dropped_edges"):
        out.append(f"Отброшено дублей связей: {c4['dropped_edges']}")

    # Пофайловые замечания адресованы ВХОДУ по номеру: пакет собирают несколько
    # агентов, и «чините вход 2» — единственная работающая адресация.
    for remark in c4.get("file_remarks") or []:
        rows = [f"ошибка: {e}" for e in remark.get("errors") or []]
        if not folded:
            rows += [f"замечание: {w}" for w in remark.get("warnings") or []]
        if rows:
            out.append(f"Вход {remark.get('file', '?')}:")
            out.extend("  • " + r for r in rows)
    return out


def family_counts(counts: dict[str, Any]) -> str:
    """Строка «что приедет» по семьям — только непустое: нули в перечне отвлекают."""
    bits = [f"{title} {counts.get(key, 0)}" for key, title in FAMILY_COUNTS if counts.get(key)]
    return "Содержимое: " + (", ".join(bits) if bits else "ничего кроме C4") + "."


def conflicts(rows: list[dict[str, Any]], *, apply_tool: str) -> list[str]:
    """Споры о ТЕЛЕ факта: один ключ описан по-разному в разных входах.

    Их рассудить может только человек (или его агент), поэтому печатаем id, чем
    спорят и что случится САМО СОБОЙ — дефолт применится, если решения не
    передать. Тела не показываем целиком: спор различают по сводке, а полный
    текст сделал бы вывод инструмента дампом всех версий всех схем.
    """
    if not rows:
        return []
    out = ["", f"Споры содержимого ({len(rows)}). Один факт описан по-разному:"]
    lines: list[str] = []
    for c in rows:
        family = FAMILY_WORD.get(str(c.get("family")), str(c.get("family")))
        lines.append(f"  «{c.get('id')}»: {family} «{c.get('key')}» у «{c.get('node_path')}»")
        for i, cand in enumerate(c.get("candidates") or []):
            mark = " [текущий в проекте]" if cand.get("current") else ""
            lines.append(
                f"      cand:{i}: {cand.get('origin_label', '?')} · "
                f"{cand.get('summary', '')}{mark}"
            )
        allow = '; «all» берёт все' if c.get("allow_all") else ""
        lines.append(f"      по умолчанию: {c.get('default')}{allow}")
    out.extend(_capped(lines, CONFLICT_CAP * 3, ("строка", "строки", "строк")))
    out.append(
        f'Чтобы решить иначе, передайте в {apply_tool} resolutions: '
        '{"<id спора>": "cand:<номер кандидата>"}. Без этого применится дефолт.'
    )
    return out


# ── Вопросы остатка слияния (RemainderOut, MCP 0.12.0) ───────────────────────
#
# То, что слияние не решило само, сервер отдаёт структурой; интерфейс задаёт по ней
# вопросы, ответы уезжают применению JSON-полем decisions (app/unified_apply.
# parse_decisions). Здесь — те же вопросы текстом: id, суть, дефолт без ответа и форма
# ответа. Замечание печатается один раз, как в окне ввоза: ставшее вопросом — вопросом,
# остальные — пунктом свёртки «Придётся подправить вручную»; сырые строки при
# присланном остатке не печатаются (c4_preview, folded).

REMAINDER_CAP = 30  # вопросов одного вида: больше тридцати разбирают в интерфейсе
TARGETS_CAP = 10  # возможных целей связи и путей группы в одном вопросе

# Поле спора словами (FieldDisputeOut.field) — как в вопросах интерфейса, с причастием по
# роду: «описание задано», «технология задана», «статус задан».
FIELD_WORD = {
    "description": ("описание", "задано"),
    "technology": ("технология", "задана"),
    "role": ("роль", "задана"),
    "shape": ("форма", "задана"),
    "status": ("статус", "задан"),
    "element": ("элемент архитектуры", "задан"),
}
LIFECYCLE_WORD = {"existing": "существует", "planned": "проектируется", "deprecated": "выводится"}
ELEMENT_END_WORD = {"system": "систему", "container": "контейнер"}
ELEMENT_FROM_WORD = {"system": "системы", "container": "контейнера"}


def _field_value(field: str, value: str) -> str:
    """Значение спора словами: форма, статус и элемент приходят кодами контракта."""
    words = {"shape": SHAPE_WORD, "status": LIFECYCLE_WORD, "element": ELEMENT_WORD}.get(field, {})
    return words.get(value, value)


def _source(label: object) -> str:
    """«Из файла a.yaml» → «из файла a.yaml» внутри скобок."""
    text = str(label or "")
    return text[:1].lower() + text[1:]


def _ref(qid: object) -> str:
    """id вопроса в ответе — JSON-строкой: в id бывают «|», «/» и кавычки-ёлочки."""
    return json.dumps(str(qid), ensure_ascii=False)


def _paths(items: list[str], cap: int = TARGETS_CAP) -> str:
    shown = ", ".join(items[:cap])
    return shown + (f" и ещё {len(items) - cap}" if len(items) > cap else "")


def _field_question(d: dict[str, Any]) -> list[str]:
    field = str(d.get("field"))
    cands = list(d.get("candidates") or [])
    word, given = FIELD_WORD.get(field, (field, "задано"))
    out = [f"  • {_ref(d.get('id'))}: {word} у «{d.get('node_path')}» {given} по-разному в "
           f"{len(cands)} файлах:"]
    for i, c in enumerate(cands):
        mark = " [текущее в проекте]" if c.get("current") else ""
        out.append(f"      {i}: «{_field_value(field, str(c.get('value')))}» ({_source(c.get('source_label'))}){mark}")
    out.append(f"    Без ответа: {d.get('default')}. Ответ: decisions.fields[{_ref(d.get('id'))}] = номер.")
    return out


def _edge_question(e: dict[str, Any]) -> list[str]:
    element = str(e.get("container_element"))
    pair = f"«{e.get('from_path')} → {e.get('to_path')}»" + (f" («{e['label']}»)" if e.get("label") else "")
    where = (
        f"приходит в {ELEMENT_END_WORD.get(element, element)}"
        if e.get("end") == "target"
        else f"выходит из {ELEMENT_FROM_WORD.get(element, element)}"
    )
    targets = []
    for c in e.get("components") or []:
        tag = ""
        if c.get("has_children"):
            tag = " (контейнер)" if c.get("element_effective") in ("container", "component") else " (система)"
        targets.append(f"{c.get('path')}{tag}")
    kept = "системе" if element == "system" else "контейнере"
    return [
        f"  • {_ref(e.get('id'))}: связь {pair} {where} «{e.get('container_path')}» целиком; "
        f"цели внутри: {_paths(targets)}.",
        f"    Без ответа связь останется на {kept}. Ответ: decisions.edges[{_ref(e.get('id'))}] = "
        '{"to_path": "<полный путь цели>"}.',
    ]


def _pair_question(p: dict[str, Any]) -> list[str]:
    return [
        f"  • {_ref(p.get('id'))}: «{p.get('a_path')}» и «{p.get('b_path')}» — похожие имена из "
        f"разных файлов ({_source(p.get('a_source'))} и {_source(p.get('b_source'))}, оба "
        f"{p.get('where')}); связей {p.get('a_edges', 0)} и {p.get('b_edges', 0)}.",
        f"    Без ответа останутся два объекта. Ответ, если это один объект: "
        f"decisions.merges[{_ref(p.get('id'))}] = " + '{"name": "<имя склеенного>"}.',
    ]


def _group_question(g: dict[str, Any]) -> list[str]:
    paths = [str(p) for p in g.get("node_paths") or []]
    return [
        f"  • {_ref(g.get('id'))}: нет связей с остальной схемой у {len(paths)} "
        f"{_plural(len(paths), ('объекта', 'объектов', 'объектов'))}: {_paths(paths)}.",
        "    Без ответа группа останется без связей. Ответ: провести связь, decisions.new_edges = "
        f'[{{"group_id": {_ref(g.get("id"))}, "from_path": "<путь>", "to_path": "<путь>"}}].',
    ]


# Виды вопросов в порядке окна интерфейса: ключ RemainderOut и сборщик строк пункта.
REMAINDER_KINDS: list[tuple[str, Callable[[dict[str, Any]], list[str]]]] = [
    ("field_conflicts", _field_question),
    ("container_edges", _edge_question),
    ("fuzzy_pairs", _pair_question),
    ("isolated_groups", _group_question),
]


def remainder(data: dict[str, Any], *, apply_tool: str) -> list[str]:
    """Раздел «Вопросы разбора (N)» и свёртка «Придётся подправить вручную» превью ввоза.
    Пустой остаток — раздела нет."""
    out: list[str] = []
    total = sum(len(data.get(key) or []) for key, _ in REMAINDER_KINDS)
    if total:
        out += [
            "",
            f"Вопросы разбора ({total}): то, что слияние не решило само. Ответы передают в "
            f"{apply_tool} аргументом decisions; вопрос без ответа получит свой дефолт:",
        ]
        for key, build in REMAINDER_KINDS:
            items = list(data.get(key) or [])
            for item in items[:REMAINDER_CAP]:
                out.extend(build(item))
            if len(items) > REMAINDER_CAP:
                out.append(f"  и ещё {len(items) - REMAINDER_CAP} таких же вопросов, их удобнее разобрать в интерфейсе")
    manual = [str(u.get("text")) for u in data.get("unfixable") or []]
    if manual:
        out += ["", f"Придётся подправить вручную ({len(manual)}):"]
        out.extend("  • " + m for m in manual)
    return out


def unified_preview(data: dict[str, Any]) -> str:
    """Сводка dry-run единого ввоза (UnifiedPreviewOut): N входов любого типа."""
    if not data.get("ok"):
        rows = [str(e) for e in (data.get("errors") or [])] or ["причина не названа"]
        return "Импорт НЕ пройдёт. Ошибки:\n" + "\n".join("  • " + e for e in rows)

    out: list[str] = []
    # Остаток прислан — замечания печатает только он (вопросы и свёртка), см. c4_preview.
    folded = isinstance(data.get("remainder"), dict)
    rest = _dict(data.get("remainder"))
    c4 = data.get("c4")
    if isinstance(c4, dict):
        out.extend(c4_preview(c4, folded))
    else:
        out.append("C4-схемы во входах нет, поэтому приедет только содержимое архивов.")
    out.append(family_counts(_dict(data.get("families"))))
    out.extend(conflicts(list(data.get("family_conflicts") or []), apply_tool="archmap_import_apply"))

    warnings = [] if folded else [str(w) for w in (data.get("warnings") or [])]
    if warnings:
        out.append("")
        out.append(f"Предупреждения ({len(warnings)}):")
        out.extend("  • " + w for w in warnings)
    out.extend(remainder(rest, apply_tool="archmap_import_apply"))

    # Имя проекта: у одного архива оно приедет из манифеста, во всех остальных
    # случаях его обязан задать вызывающий — иначе применение откажет.
    if data.get("name_source") == "manifest":
        out.append(
            f"\nИмя проекта возьмётся из манифеста: «{data.get('manifest_name') or '—'}»"
            " (передайте name, чтобы назвать иначе)."
        )
    else:
        out.append("\nИмя проекта придётся задать самому: аргумент name у archmap_import_apply.")
    out.append("Ничего не создано. Для создания вызовите archmap_import_apply.")
    return "\n".join(out)


def _channel_stubs_line(data: dict[str, Any]) -> list[str]:
    """Заглушки каналов по связям схемы — строка только когда они заведены."""
    n = int(data.get("channel_stubs") or 0)
    if not n:
        return []
    return [
        f"Каналов брокеров заведено по связям схемы: {n} "
        f"{_plural(n, ('заглушка', 'заглушки', 'заглушек'))} без описания. Дозалейте "
        "пакет каналов (archmap_facts_prompt family=channels)."
    ]


def unified_result(data: dict[str, Any]) -> str:
    """Отчёт создания проекта (ArchiveImportResult): что именно легло в новый проект."""
    out = [
        f"Проект «{data.get('project_name')}» создан: объектов {data.get('nodes', 0)}, "
        f"связей {data.get('edges', 0)}. id={data.get('project_id')}"
    ]
    out.append(
        f"Схем логики: {data.get('docs_created', 0)}; спецификаций OpenAPI: {data.get('specs_applied', 0)}."
    )
    out.extend(_channel_stubs_line(data))
    out.extend(_family_reports(data))
    out.extend(_processes_report(list(data.get("processes") or [])))
    if data.get("resolved_conflicts"):
        out.append(f"Разрешено споров содержимого: {data['resolved_conflicts']}.")
    out.extend(problems(data))
    return "\n".join(out)


def into_preview(data: dict[str, Any]) -> str:
    """Сводка dry-run ДОГРУЗКИ архивов к живому проекту (IntoPreviewOut).

    Числа тут про ДИФФ: что появится, а не что лежит в архивах. Дефолт спора с
    живым — «оставить моё», поэтому перезапись случается только явным выбором.
    """
    if not data.get("ok"):
        rows = [str(e) for e in (data.get("errors") or [])] or ["причина не названа"]
        return "Догрузка НЕ пройдёт. Ошибки:\n" + "\n".join("  • " + e for e in rows)

    out = [
        f"Приедет нового: объектов {data.get('nodes_new', 0)}, связей {data.get('edges_new', 0)}."
    ]
    # Самое спорное решение догрузки — «это тот же объект»: до Ф2 она о нём
    # молчала, показывая только новое. Называем и находки, и основание каждой.
    matched = int(data.get("nodes_matched") or 0)
    if matched:
        out.append(
            f"Найдено в проекте: {matched} "
            f"{_plural(matched, ('объект', 'объекта', 'объектов'))}"
        )
        shown = list(data.get("matched_nodes") or [])
        for m in shown:
            path = str(m.get("path", ""))
            out.append(f"  • {path} · {basis_label(str(m.get('basis')), path)}")
        if matched > len(shown):
            out.append(f"  и ещё {matched - len(shown)}")
    # Новые объекты — с их якорями: «(без якоря)» значит, что следующая догрузка
    # найдёт объект только по имени внутри контейнера.
    new_nodes = list(data.get("new_nodes") or [])
    if new_nodes:
        out.append("Новые объекты:")
        for n in new_nodes:
            source = n.get("source")
            tail = f" (источник: {anchor_value(source)})" if anchor_kind(source) else " (без источника)"
            out.append(f"  • {n.get('path', '?')}{tail}")
    else:
        # Старое поле — запасной путь: контракты превью только дополняются, и
        # отчёт не должен онеметь, если новых узлов перечень пришёл прежним видом.
        paths = [str(p) for p in (data.get("nodes_new_paths") or [])]
        if paths:
            out.append("Новые объекты: " + ", ".join(paths))
    out.append(family_counts(_dict(data.get("families"))))
    out.extend(
        conflicts(list(data.get("family_conflicts") or []), apply_tool="archmap_import_into_apply")
    )

    # Остаток прислан — замечания догрузки (свои и слияния) печатает только его
    # свёртка, как в окне; замечания живого проекта о самом себе туда не входят
    # намеренно — это дело рекомендаций, а не догрузки. Без остатка — сырые строки.
    folded = isinstance(data.get("remainder"), dict)
    rest = _dict(data.get("remainder"))
    warnings = [] if folded else [str(w) for w in (data.get("warnings") or [])]
    if warnings:
        out.append("")
        out.append(f"Предупреждения ({len(warnings)}):")
        out.extend("  • " + w for w in warnings)
    out.extend(remainder(rest, apply_tool="archmap_import_into_apply"))

    out.append("")
    out.append(
        f"Для применения передайте base_graph_rev={data.get('base_graph_rev', 0)} и "
        f"base_meta_rev={data.get('base_meta_rev', 0)}: они защищают от параллельной "
        "правки проекта (при расхождении будет 409, тогда перечитайте превью)."
    )
    out.append("Ничего не записано. Для записи вызовите archmap_import_into_apply.")
    return "\n".join(out)


def into_result(data: dict[str, Any]) -> str:
    """Отчёт применения догрузки (IntoApplyOut): что тронуто в живом проекте."""
    out = [
        f"Догружено: объектов создано {data.get('nodes_created', 0)}, "
        f"дополнено {data.get('nodes_filled', 0)}, связей создано {data.get('edges_created', 0)}."
    ]
    out.append(
        f"Схем логики создано {data.get('docs_created', 0)}, "
        f"заменено {data.get('docs_replaced', 0)}; спецификаций применено "
        f"{data.get('specs_applied', 0)}; параметров заменено {data.get('params_replaced', 0)}."
    )
    out.extend(_channel_stubs_line(data))
    out.extend(_family_reports(data))
    out.extend(_processes_report(list(data.get("processes") or [])))
    if data.get("resolved_conflicts"):
        out.append(f"Разрешено споров содержимого: {data['resolved_conflicts']}.")
    out.extend(problems(data))
    out.append(
        f"\nНовые ревизии проекта: graph_rev={data.get('graph_rev', 0)}, "
        f"meta_rev={data.get('meta_rev', 0)}."
    )
    return "\n".join(out)


def _family_reports(data: dict[str, Any]) -> list[str]:
    """Отчёты трёх семей фактов — РОДНЫЕ, те же, что у BYOA-дозаливки: вторых
    форматов отчёта не заводим (норма эпика архива)."""
    out: list[str] = []
    for key in ("db", "channels", "config"):
        report = data.get(key)
        if not isinstance(report, dict):
            continue
        family = {"db": "tables", "channels": "channels", "config": "config"}[key]
        out.append("")
        out.append(facts_report(report, family, applied=True))
    return out


def _processes_report(items: list[dict[str, Any]]) -> list[str]:
    """Процессы: сколько шагов встало на каналы схемы и сколько осталось висеть.

    Повисшие и непривязанные к схемам шаги — не косметика: именно они попадают в
    алерты полноты, и агенту чинить их.
    """
    if not items:
        return []
    out = ["", f"Процессы: {len(items)}"]
    for p in items:
        bits = [
            f"шагов {p.get('messages', 0)}",
            f"на каналах {p.get('attached', 0)}",
        ]
        if p.get("dangling"):
            bits.append(f"повисло {p['dangling']} ⚠")
        if p.get("unbound"):
            bits.append(f"участников без объекта {p['unbound']}")
        if p.get("doc_linked"):
            bits.append(f"шагов со схемой {p['doc_linked']}")
        if p.get("doc_unresolved"):
            bits.append(f"схема не найдена у {p['doc_unresolved']} ⚠")
        if p.get("edge_unresolved"):
            bits.append(f"выбранная связь не найдена у {p['edge_unresolved']} ⚠")
        if p.get("unsupported"):
            bits.append(f"не поддержано: {len(p['unsupported'])}")
        out.append(f"  • {p.get('process_id')}: " + ", ".join(bits))
    return out


# ── Поиск и одна схема ───────────────────────────────────────────────────────
# Вид находки словами — в единственном числе, как подпись строки.
SEARCH_KIND_WORD = {
    "node": "объект",
    "doc": "схема",
    "spec": "спецификация",
    "table": "таблица",
    "column": "колонка",
    "channel": "канал",
    "field": "поле",
    "param": "параметр",
    "process": "процесс",
    "step": "шаг",
}
SEARCH_NEXT = (
    "Открыть найденное: схему целиком archmap_doc(doc_id), объект "
    "archmap_node(node_id), процесс с шагами archmap_processes(process_id)."
)


def _hit_tail(h: dict[str, Any]) -> str:
    """Хвост находки: что совпало. Счёт — для сравнения находок между собой."""
    matched = ", ".join(str(t) for t in h.get("matched") or [])
    return f"  [{h.get('score', 0):g}; совпало: {matched}]"


def _hit_line(h: dict[str, Any]) -> str:
    """Строка находки внутри группы схемы/спеки: номер строки и сниппет."""
    where = f"стр. {h['line_no']}" if h.get("line_no") else "заголовок"
    return f"      {where}: {h.get('snippet', '')}{_hit_tail(h)}"


def search_results(data: dict[str, Any]) -> str:
    """Выдача поиска (SearchResponse), сгруппированная по объектам.

    Порядок групп — по лучшей находке (бэкенд отдаёт по убыванию счёта). Внутри
    объекта строки одной схемы (или спеки) собраны под её заголовком с doc_id —
    именно его агент понесёт в archmap_doc. Процессы и шаги объекту не
    принадлежат: у каждого процесса своя группа с process_id.
    """
    tokens = ", ".join(str(t) for t in data.get("tokens") or [])
    hits: list[dict[str, Any]] = data.get("hits") or []
    total = int(data.get("total", 0) or 0)
    if not hits:
        return (
            f"Ничего не нашлось (искали по: {tokens}). Находкой считается строка, где "
            "совпали хотя бы два слова запроса, а схемы часто пересказывают ошибку "
            "по-русски. Попробуйте одно характерное слово из строки: имя параметра, "
            "протокола, таблицы, устройства: запрос из одного слова находит все его "
            "вхождения."
        )
    head = f"Найдено {total}"
    if total > len(hits):
        head += f", показаны лучшие {len(hits)}"
    out = [f"{head} (искали по: {tokens})"]

    # Группа → подгруппы в порядке первой находки. Ключ подгруппы: схема (doc_id),
    # спека объекта или одиночная находка.
    groups: dict[str, dict[str, list[dict[str, Any]]]] = {}
    group_head: dict[str, str] = {}
    for h in hits:
        if h.get("node_id"):
            g = f"node:{h['node_id']}"
            group_head[g] = f"▸ {h.get('node_path') or '?'}  node_id={h['node_id']}"
        else:
            g = f"process:{h.get('process_id')}"
            group_head[g] = f"▸ процесс «{h.get('title', '?')}»  process_id={h.get('process_id')}"
        kind = h.get("kind")
        if kind == "doc":
            sub = f"doc:{h.get('doc_id')}"
        elif kind == "spec":
            sub = "spec"
        else:
            sub = f"one:{len(groups.get(g, {}))}"
        groups.setdefault(g, {}).setdefault(sub, []).append(h)

    for g, subs in groups.items():
        out.append("")
        out.append(group_head[g])
        for sub, items in subs.items():
            first = items[0]
            if sub.startswith("doc:"):
                out.append(f"  • схема «{first.get('title', '?')}»  doc_id={first.get('doc_id')}")
                out.extend(_hit_line(h) for h in items)
            elif sub == "spec":
                out.append("  • OpenAPI-спецификация объекта (archmap_node с include_spec)")
                out.extend(_hit_line(h) for h in items)
            else:
                out.append(_single_hit(first))
                continue
            more = int(first.get("more_in_group", 0) or 0)
            if more:
                where = "в спецификации" if sub == "spec" else "в этой схеме"
                lines = _plural(more, ("строка", "строки", "строк"))
                out.append(f"      и ещё {more} {lines} {where}")
    out.append("")
    out.append(SEARCH_NEXT)
    return "\n".join(out)


def _single_hit(h: dict[str, Any]) -> str:
    """Непострочная находка: объект, таблица, колонка, канал, поле, параметр,
    процесс, шаг."""
    kind = str(h.get("kind", "?"))
    word = SEARCH_KIND_WORD.get(kind, kind)
    if kind in ("node", "process"):
        line = f"  • {word}: {h.get('snippet', '')}"
    elif kind == "step":
        line = f"  • {word}: {h.get('snippet', '')}  message_id={h.get('message_id')}"
        if h.get("doc_id"):
            line += f" (задокументирован схемой doc_id={h['doc_id']})"
    else:
        line = f"  • {word} {h.get('title', '?')}: {h.get('snippet', '')}"
    return line + _hit_tail(h)


def doc_card(detail: dict[str, Any]) -> str:
    """Одна схема логики (NodeDocDetail): адрес, вид, эндпоинт, заглушка,
    участие в процессах и полный текст."""
    kind = str(detail.get("kind", "?"))
    head = KIND_WORD.get(kind, kind)
    if detail.get("operation"):
        head += f" · {detail['operation']}"
    out = [
        f"Объект: {detail.get('node_path', '?')}  node_id={detail.get('node_id')}",
        f"Схема: «{detail.get('name', '?')}» ({head})  doc_id={detail.get('id')}",
    ]
    if detail.get("described") is False:
        out.append("Не описана: это заглушка разведки, тела у схемы нет.")
    procs: list[dict[str, Any]] = detail.get("processes") or []
    if procs:
        n = len(procs)
        out.append(f"В {n} {_plural(n, ('процессе', 'процессах', 'процессах'))}:")
        for p in procs:
            steps = int(p.get("steps", 0) or 0)
            out.append(
                f"  • {p.get('process_name', '?')} · {steps} "
                f"{_plural(steps, ('шаг', 'шага', 'шагов'))}  process_id={p.get('process_id')}"
            )
    else:
        out.append("В процессах шаги этой схемой не задокументированы.")
    if detail.get("described") is not False:
        out.append("")
        # Хвостовые переводы строк тела — не содержание: без обрезки перед
        # закрывающей оградой висела пустая строка (живой прогон 2026-09-29).
        out.append("```mermaid\n" + str(detail.get("content", "")).rstrip() + "\n```")
    return "\n".join(out)


# ── Версии документации объекта (docs/tasks/doc-versions.md §8) ──────────────
#
# Категории элемента дельты словами — один словарь на весь вывод: строка дельты,
# «изменено: …» у версии и перечень незафиксированного говорят одними словами.
# Строчными, потому что слово стоит и внутри фразы («изменено: схема логики «A»»);
# в начале строки дельты оно поднимается с заглавной. Статусы — в среднем роде:
# элемент бывает схемой, связью, таблицей, а согласовывать род по категории в
# тексте для агента незачем (интерфейс это делает, там слова на экране).
VERSION_CATEGORY_WORD = {
    "props": "свойства",
    "edges": "связь",
    "doc": "схема логики",
    "spec": "OpenAPI",
    "db": "таблица",
    "channels": "канал",
    "config": "конфигурация",
    "placement": "размещение",
    "approval": "статус страницы",
    "process": "процесс",
}
VERSION_STATUS_WORD = {"added": "новое", "removed": "удалено", "changed": "изменено"}

# Строка «изменено: …» у версии — подсказка, а не отчёт: пять элементов и счётчик
# остального. Полный перечень — archmap_version_diff той же версии.
CHANGED_BRIEF_CAP = 5
# Список элементов дельты режется ПО КАТЕГОРИЯМ, а не общим хвостом: сервер сортирует
# по категории, и у первой версии корня (всё «новое») общий кап съел бы свойствами
# и связями сотен объектов схемы логики и процессы — то, о чём агент и спрашивает.
VERSION_ITEMS_CAP = 40

# Метка строки таблицы в представлении элемента (VersionRow.mark): добавлена,
# удалена, изменена (ячейка «было → стало»), только переставлена; пусто — контекст.
ROW_MARK = {"add": "+", "del": "−", "mod": "~", "move": "↕", "": " "}
# Метка построчной дельты текста (DiffLine.mark) — как в unified diff; «mod» —
# заголовок куска «@@» или смена свойства схемы, печатается как есть.
LINE_MARK = {"add": "+", "del": "-", "": " "}

DIFF_NEXT = (
    "Дельта одного элемента: archmap_version_diff с item (те же version и base). "
    "Текст схемы, спецификации или процесса на версии: archmap_version_doc."
)


def _version_item_label(item: dict[str, Any]) -> str:
    """«схема логики «Создать заказ»». Имя, совпадающее со словом категории (у спеки
    оно всегда «OpenAPI»), не повторяется."""
    cat = str(item.get("category", "?"))
    word = VERSION_CATEGORY_WORD.get(cat, cat)
    name = str(item.get("name") or "")
    return f"{word} «{name}»" if name and name != word else word


def changed_brief(items: list[dict[str, Any]]) -> str:
    """Короткий перечень элементов (VersionChanged или VersionItem): категория и имя,
    у нового и удалённого — пометка в скобках; дальше пятого — «и ещё M»."""
    parts: list[str] = []
    for item in items[:CHANGED_BRIEF_CAP]:
        label = _version_item_label(item)
        status = str(item.get("status", ""))
        if status in ("added", "removed"):
            label += f" ({VERSION_STATUS_WORD[status]})"
        parts.append(label)
    rest = len(items) - CHANGED_BRIEF_CAP
    tail = f" и ещё {rest}" if rest > 0 else ""
    return ", ".join(parts) + tail


def _version_when(raw: Any) -> str:
    """Время версии: «2026-10-22 10:15 UTC». Зону называем явно — агент и человек могут
    жить в разных; неразборчивое время печатается как пришло."""
    try:
        moment = datetime.fromisoformat(str(raw))
    except ValueError:
        return str(raw)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def _version_kind(version: dict[str, Any]) -> str | None:
    """Вид автоматической версии словами; у ручной — ничего."""
    kind = version.get("kind")
    if kind == "pre_restore":
        return "перед откатом"
    if kind == "pre_delete":
        return "перед удалением"
    if kind == "pre_replace":
        return "перед заменой процесса"
    if kind == "restore":
        source = version.get("restored_from")
        return f"откат к v{source}" if source is not None else "откат"
    return None


def version_list(title: str, data: dict[str, Any]) -> str:
    """Список версий (VersionList): заголовок, незафиксированное с последней версии,
    версии новыми сверху с короткой строкой «изменено»."""
    rows: list[dict[str, Any]] = data.get("versions") or []
    pending: dict[str, Any] = data.get("pending") or {}
    out = [title]
    if not rows:
        out.append("Версий ещё нет.")
        return "\n".join(out)

    last = max(int(v.get("number", 0)) for v in rows)
    items: list[dict[str, Any]] = pending.get("items") or []
    if items:
        out.append(f"Есть изменения с v{last}: {changed_brief(items)}")
    elif pending.get("changed"):
        out.append(f"Есть изменения с v{last}.")
    else:
        out.append(f"Изменений с v{last} нет.")

    out.append("")
    for v in rows:
        bits = [
            f"v{v.get('number', '?')}",
            str(v.get("comment") or ""),
            _version_when(v.get("created_at")),
            # null — пользователь удалён: история остаётся, автора у неё больше нет.
            str(v.get("author") or "автор удалён"),
        ]
        # Вид автоверсии не печатаем: её комментарий («Перед откатом к vN», «Откат к vN»)
        # уже называет его, а повтор в конце строки — шум.
        out.append("• " + " · ".join(bits))
        changed: list[dict[str, Any]] = (v.get("stats") or {}).get("changed") or []
        if changed:
            out.append(f"    изменено: {changed_brief(changed)}")
    out.append("")
    out.append(
        "Что изменилось в версии: archmap_version_diff с version. "
        "С версии до текущего состояния: base=live."
    )
    return "\n".join(out)


def _version_ref(ref: dict[str, Any] | None) -> str:
    """Сторона сравнения (VersionRef): версия с комментарием, текущее состояние
    (number — null) или пустое начало (стороны нет: первая версия против «предыдущей»)."""
    if ref is None:
        return "с начала"
    number = ref.get("number")
    if number is None:
        return "текущее состояние"
    comment = ref.get("comment")
    return f"v{number} ({comment})" if comment else f"v{number}"


def _version_item_line(item: dict[str, Any]) -> str:
    """«Схема логики «Создать заказ» (Заказы / Сервис заказов): изменено, +3 −2»."""
    label = _version_item_label(item)
    label = label[:1].upper() + label[1:]
    path = item.get("node_path")
    where = f" ({path})" if path else ""
    status = str(item.get("status", "?"))
    summary = item.get("summary")
    tail = f", {summary}" if summary else ""
    return f"{label}{where}: {VERSION_STATUS_WORD.get(status, status)}{tail}"


def version_diff(owner: str, data: dict[str, Any]) -> str:
    """Элементы дельты (VersionDiff) — строка на элемент, item в конце строки: им
    агент спрашивает подробности одного элемента."""
    head = f"{owner} · {_version_ref(data.get('base'))} → {_version_ref(data.get('target'))}"
    items: list[dict[str, Any]] = data.get("items") or []
    if not items:
        return f"{head}\nИзменений нет."

    groups: dict[str, list[str]] = {}
    for item in items:
        line = f"• {_version_item_line(item)}  item={item.get('item_id')}"
        groups.setdefault(str(item.get("category")), []).append(line)
    out = [head, ""]
    for lines in groups.values():
        out.extend(_capped(lines, VERSION_ITEMS_CAP, ("элемент", "элемента", "элементов")))
    out.append("")
    out.append(DIFF_NEXT)
    return "\n".join(out)


def _version_base_phrase(number: int, base: str) -> str:
    """С чем сравнивали одну дельту: ответ ручки элемента сторон не называет, а base
    у вызова на руках."""
    if base == "prev":
        return f"v{number} против предыдущей версии"
    if base == "live":
        return f"v{number} → текущее состояние"
    return f"v{base} → v{number}"


def _version_view(view: dict[str, Any]) -> list[str]:
    """Одно представление элемента (VersionView) строками. Форма ровно одна: text —
    как есть, lines — построчная дельта со знаками, columns + rows — таблица ячейками
    через « | ». Все поля пусты — элемента на этой стороне нет."""
    text = view.get("text")
    if text is not None:
        return [str(text)] if str(text) else ["(пусто)"]
    lines: list[dict[str, Any]] | None = view.get("lines")
    if lines:
        out: list[str] = []
        for ln in lines:
            mark = str(ln.get("mark", ""))
            body = str(ln.get("text", ""))
            # Заголовок куска «@@» и смена свойства схемы — строки без знака.
            out.append(body if mark == "mod" else LINE_MARK.get(mark, " ") + body)
        return out
    columns: list[str] | None = view.get("columns")
    rows: list[dict[str, Any]] | None = view.get("rows")
    if columns is not None and rows:
        table = ["  " + " | ".join(str(c) for c in columns)]
        for row in rows:
            mark = ROW_MARK.get(str(row.get("mark", "")), " ")
            table.append(f"{mark} " + " | ".join(str(c) for c in row.get("cells") or []))
        return table
    return ["(нет)"]


def version_item(
    owner: str, number: int, base: str, detail: dict[str, Any], *, with_sides: bool
) -> str:
    """Один элемент дельты (VersionItemDetail): строка элемента и «изменения»; с
    with_sides — ещё «было» и «стало» теми же правилами."""
    item: dict[str, Any] = detail.get("item") or {}
    out = [
        f"{owner} · {_version_base_phrase(number, base)}",
        f"{_version_item_line(item)}  item={item.get('item_id')}",
        "",
        "ИЗМЕНЕНИЯ:",
        *_version_view(detail.get("changes") or {}),
    ]
    if with_sides:
        out += ["", "БЫЛО:", *_version_view(detail.get("before") or {})]
        out += ["", "СТАЛО:", *_version_view(detail.get("after") or {})]
    return "\n".join(out)


def version_text(label: str, number: int, data: dict[str, Any], *, fence: str) -> str:
    """Текст на версии (VersionText): «Схема логики «Имя» (vN)» и тело в ограде."""
    body = str(data.get("text", "")).rstrip()
    return f"{label} «{data.get('name', '?')}» (v{number})\n```{fence}\n{body}\n```"


def version_created(data: dict[str, Any]) -> str:
    """Итог фиксации (VersionOut): номер, комментарий и что изменено относительно
    предыдущей версии объекта (у первой — относительно пустого)."""
    changed: list[dict[str, Any]] = (data.get("stats") or {}).get("changed") or []
    tail = (
        f"; изменено: {changed_brief(changed)}"
        if changed
        else "; относительно предыдущей версии ничего не изменилось"
    )
    return f"v{data.get('number', '?')} зафиксирована: {data.get('comment', '')}{tail}"


# ── Удаление пачкой (POST /deletions) ────────────────────────────────────────

DELETION_KIND_WORD = {
    "node": "объект", "edge": "связь", "doc": "схема логики", "process": "процесс",
}
# Итог «сколько уйдёт»: поле DeletionTotals → формы числительного. Порядок — порядок фразы.
DELETION_TOTALS = (
    ("processes", ("процесс", "процесса", "процессов")),
    ("nodes", ("объект", "объекта", "объектов")),
    ("edges", ("связь", "связи", "связей")),
    ("docs", ("схема логики", "схемы логики", "схем логики")),
    ("facts", ("запись фактов", "записи фактов", "записей фактов")),
    ("instances", ("размещение", "размещения", "размещений")),
)


def _deletion_totals(totals: dict[str, Any]) -> str:
    parts = [
        f"{n} {_plural(n, forms)}"
        for key, forms in DELETION_TOTALS
        if (n := int(totals.get(key) or 0))
    ]
    return ", ".join(parts) if parts else "ничего"


def deletion_report(pname: str, data: dict[str, Any]) -> str:
    """Итог удаления пачкой (DeletionOut): пункты, сколько уйдёт всего, к какой версии
    откатывать. dry_run — то же в будущем времени, без номера версии."""
    dry = bool(data.get("dry_run"))
    items: list[dict[str, Any]] = data.get("items") or []
    label_of = {str(i.get("id")): str(i.get("label", "")) for i in items}
    out = [f"В проекте «{pname}» " + ("будет удалено:" if dry else "удалено:")]
    for item in items:
        word = DELETION_KIND_WORD.get(str(item.get("kind")), str(item.get("kind")))
        line = f"  • {word} {item.get('label', '')}  id={item.get('id')}"
        covered = item.get("covered_by")
        if covered:
            line += f" (вместе с «{label_of.get(str(covered), covered)}»)"
        out.append(line)
    totals: dict[str, Any] = data.get("totals") or {}
    out.append(("Всего уйдёт: " if dry else "Всего ушло: ") + _deletion_totals(totals) + ".")
    links = int(totals.get("process_links") or 0)
    if links:
        out.append(
            f"В процессах опустеют привязки к удалённому: {links} (участник без объекта, "
            "процесс без области, шаг без связи или схемы логики). Откат версии их не вернёт."
        )
    version: dict[str, Any] = data.get("version") or {}
    where = (
        f"объекта «{version['label']}»" if version.get("label") else "всего проекта"
    )
    number = version.get("number")
    if dry:
        out.append(
            f"Перед удалением ArchMap сохранит версию {where}, если с последней были изменения. "
            "Удалить: тот же вызов без dry_run."
        )
    elif version.get("created"):
        out.append(f"Перед удалением сохранена версия v{number} {where}.")
    else:
        out.append(f"С последней версии v{number} {where} изменений не было, удалённое лежит в ней.")
    if not dry:
        out.append(
            f"Вернуть удалённое может человек: откат к v{number} в истории версий {where} "
            "в интерфейсе ArchMap."
        )
    if int(totals.get("processes") or 0):
        out.append(
            "Процесс откат не вернёт: его текст остаётся в версии всего проекта "
            "(archmap_version_doc с process_id), ввезти заново можно archmap_process_apply."
        )
    return "\n".join(out)


# ── Ввоз процесса из mermaid (POST /processes/import…) ───────────────────────

# Почему шаг не встал на связь — словами для агента (ImportStepStatus бэкенда).
STEP_PROBLEM = {
    "no_channel": "связи между объектами в эту сторону нет",
    "ambiguous": (
        "подходящих связей несколько: после записи выберите связь шагу (archmap_step_docs, "
        "затем archmap_bind_step с edge_id)"
    ),
    "unbound": "участник без объекта",
}


def _participant_line(part: dict[str, Any], overrides: set[str]) -> str:
    name = f"{part.get('name')}"
    alias = str(part.get("alias"))
    head = f"  • {name}" + (f" (алиас {alias})" if alias != name else "")
    cands: list[dict[str, Any]] = part.get("candidates") or []
    if alias in overrides:
        return head + ": сопоставление из mapping"
    if part.get("node_id"):
        chosen = next((c for c in cands if str(c.get("id")) == str(part["node_id"])), {})
        where = f" в «{chosen['parent_name']}»" if chosen.get("parent_name") else ""
        return head + f": объект «{chosen.get('name', name)}»{where}  id={part['node_id']}"
    if not cands:
        return head + ": объекта с таким именем нет, участник будет без объекта"
    options = "; ".join(
        f"«{c.get('name')}»" + (f" в «{c['parent_name']}»" if c.get("parent_name") else "")
        + f" id={c.get('id')}"
        for c in cands
    )
    return head + f": объектов с таким именем несколько, выберите в mapping: {options}"


def _step_problems(data: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for st in data.get("steps") or []:
        number = int(st.get("order", 0)) + 1
        caption = f" «{st['caption']}»" if st.get("caption") else ""
        what = f"  {number}. {st.get('from_name')} → {st.get('to_name')}{caption}"
        problem = STEP_PROBLEM.get(str(st.get("status")))
        if problem:
            lines.append(f"{what}: {problem}")
        if st.get("doc_status") == "unresolved":
            lines.append(f"{what}: схема логики «{st.get('doc_address')}» не найдена или неоднозначна")
        if st.get("edge_status") == "unresolved":
            lines.append(
                f"{what}: связь «{st.get('edge_address')}» не найдена среди подходящих шагу "
                "или неоднозначна"
            )
    return lines


def _steps_summary(data: dict[str, Any], total: int) -> str:
    return (
        f"Шагов {total}: на связях {int(data.get('attached') or 0)}, внутренних "
        f"{int(data.get('self_messages') or 0)}, без связи {int(data.get('dangling') or 0)}."
    )


def process_import_preview(
    pname: str,
    data: dict[str, Any],
    *,
    name: str,
    replacing: str | None,
    overrides: Iterable[str] = (),
) -> str:
    """Превью ввоза процесса (ProcessImportPreview): сопоставление участников, прогноз
    по шагам (только проблемные), не разобранные строки и что делать дальше. name —
    каким процесс будет называться (при замене без имени — прежнее)."""
    head = f"Проект «{pname}» · проверка процесса «{name}»"
    if replacing is not None:
        head += (
            f" вместо содержимого процесса «{replacing}» (перед заменой ArchMap сохранит "
            "версию проекта)"
        )
    keys = set(overrides)
    out = [head, "УЧАСТНИКИ:", *(_participant_line(p, keys) for p in data.get("participants") or [])]
    out.append(_steps_summary(data, int(data.get("message_count") or 0)))
    problems = _step_problems(data)
    if problems:
        out += ["ШАГИ, КОТОРЫЕ НЕ ВСТАНУТ НА СВЯЗЬ ИЛИ СХЕМУ:", *problems]
    unsupported: list[str] = data.get("unsupported") or []
    if unsupported:
        out += ["НЕ РАЗОБРАНО (в процесс не попадёт):", *(f"  {line}" for line in unsupported)]
    out.append("Записать: archmap_process_apply с тем же text и mapping.")
    return "\n".join(out)


def process_import_result(
    pname: str, result: dict[str, Any], preview: dict[str, Any], *, name: str, replaced: bool
) -> str:
    """Итог записи процесса (ProcessImportResult / ProcessReplaceResult)."""
    pid = result.get("process_id")
    head = (
        f"В проекте «{pname}» заменено содержимое процесса «{name}»  id={pid}"
        if replaced
        else f"В проекте «{pname}» создан процесс «{name}»  id={pid}"
    )
    parts = int(result.get("participants") or 0)
    unbound = int(result.get("unbound") or 0)
    out = [
        head,
        f"Участников {parts}" + (f", из них без объекта {unbound}" if unbound else "")
        + f"; фрагментов {int(result.get('fragments') or 0)}.",
        _steps_summary(result, int(result.get("messages") or 0)),
    ]
    linked, unresolved = int(result.get("doc_linked") or 0), int(result.get("doc_unresolved") or 0)
    if linked or unresolved:
        out.append(f"Привязок к схемам логики: {linked}, не найдено {unresolved}.")
    chosen, lost = int(result.get("edge_linked") or 0), int(result.get("edge_unresolved") or 0)
    if chosen or lost:
        out.append(f"Выбранных связей: {chosen}, не найдено {lost}.")
    problems = _step_problems(preview)
    if problems:
        out += ["ШАГИ БЕЗ СВЯЗИ ИЛИ СХЕМЫ (видны в рекомендациях проекта):", *problems]
    unsupported: list[str] = result.get("unsupported") or []
    if unsupported:
        out += ["НЕ РАЗОБРАНО (в процесс не попало):", *(f"  {line}" for line in unsupported)]
    if replaced:
        number = result.get("version_number")
        if result.get("version_created"):
            out.append(
                f"Перед заменой сохранена версия v{number} всего проекта: прежний текст процесса "
                "в ней (archmap_version_doc с process_id)."
            )
        else:
            out.append(
                f"С последней версии v{number} всего проекта изменений не было: прежний текст "
                "процесса лежит в ней."
            )
    return "\n".join(out)
