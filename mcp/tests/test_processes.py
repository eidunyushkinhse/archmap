"""Процессы в MCP: сводка обязана говорить теми полями, что бэкенд правда отдаёт.

Прежняя версия печатала «участников ?» и «? → ?»: в ProcessListItem нет
participant_count, а концы шага — УЧАСТНИКИ (from_participant_id), не узлы.
Тот же класс дефекта чинили в Ф2 у карточки, и ловится он одинаково: фикстуры
собираются САМИМИ схемами бэкенда, поэтому выдуманное поле роняет тест, а не
зеленеет до первого живого вызова.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from conftest import FakeApi, backend

from archmap_mcp import tools
from archmap_mcp.client import ArchMapClient, ArchMapError

PROC = "22222222-2222-2222-2222-222222222222"
BUYER = "33333333-3333-3333-3333-333333333331"
ORDERS = "33333333-3333-3333-3333-333333333332"
M1 = "44444444-4444-4444-4444-444444444441"
M2 = "44444444-4444-4444-4444-444444444442"
DOC = "55555555-5555-5555-5555-555555555551"
NODE = "66666666-6666-6666-6666-666666666661"


def dump(model: str, **fields: Any) -> dict[str, Any]:
    """Ответ бэкенда как он есть: модель собирается, валидируется, сериализуется."""
    return getattr(backend("schemas.process"), model)(**fields).model_dump(mode="json")


def item(**over: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "id": PROC, "name": "Оформление заказа", "scope_node_id": None,
        "scope_name": None, "message_count": 4, "statuses": ["existing"],
    }
    fields.update(over)
    return dump("ProcessListItem", **fields)


def participant(**over: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "id": BUYER, "node_id": NODE, "name": "Покупатель", "role": None,
        "shape": "person", "is_external": True, "status": "existing", "order": 0,
    }
    fields.update(over)
    return dump("ParticipantOut", **fields)


def message(**over: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "id": M1, "order": 0, "edge_id": None, "leg": "forward", "kind": "forward",
        "caption": "создать заказ", "technology": "HTTP",
        "from_participant_id": BUYER, "to_participant_id": ORDERS,
        "valid": True, "version": 3,
    }
    fields.update(over)
    return dump("MessageOut", **fields)


def detail(**over: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "id": PROC, "name": "Оформление заказа", "scope_node_id": None,
        "scope_name": None,
        "participants": [
            participant(),
            participant(id=ORDERS, node_id=None, name="Сервис заказов", shape="service",
                        is_external=False, order=1),
        ],
        "messages": [message()],
        "fragments": [],
    }
    fields.update(over)
    return dump("ProcessDetail", **fields)


# ── Список ───────────────────────────────────────────────────────────────────

async def test_список_процессов_называет_область_и_число_шагов(
    client: ArchMapClient, api: FakeApi
) -> None:
    api.get("/processes", [
        item(),
        item(id=M1, name="Возврат", scope_node_id=NODE, scope_name="Ярмарка / Заказы",
             message_count=11),
    ])

    out = await tools.call("archmap_processes", {"project": "Ярмарка"}, client)

    # «Участников N» здесь не бывает вовсе — контракт списка их не считает.
    assert "участников" not in out
    assert "Оформление заказа · область: весь проект, шагов 4" in out
    assert "Возврат · область: Ярмарка / Заказы, шагов 11" in out
    assert f"id={PROC}" in out


# ── Шаги ─────────────────────────────────────────────────────────────────────

async def test_шаг_печатает_имена_концов_привязку_и_версию(
    client: ArchMapClient, api: FakeApi
) -> None:
    api.get(f"/processes/{PROC}", detail(messages=[
        message(doc_id=DOC, doc_node_id=NODE, doc_name="POST /orders",
                doc_node_path="Ярмарка / Заказы"),
        message(id=M2, order=1, leg="return", kind="return", caption="ответ",
                from_participant_id=ORDERS, to_participant_id=BUYER,
                technology=None, version=1),
    ]))

    out = await tools.call(
        "archmap_processes", {"project": "Ярмарка", "process_id": PROC}, client
    )

    assert "0. Покупатель → Сервис заказов: создать заказ" in out
    assert "1. Сервис заказов → Покупатель: ответ" in out
    assert "· ответ" in out  # плечо названо словом, а не кодом kind
    assert "→ схема «POST /orders» (Ярмарка / Заказы)" in out
    assert "· схема не привязана" in out
    # id и version — вход archmap_bind_step: без них пришлось бы перечитывать процесс.
    assert f"id={M1} version=3" in out
    assert f"id={M2} version=1" in out


async def test_сломанный_шаг_назван_словами_интерфейса(
    client: ArchMapClient, api: FakeApi
) -> None:
    api.get(f"/processes/{PROC}", detail(messages=[
        message(valid=False, invalid_reason="no_edge"),
        message(id=M2, order=1, valid=False, invalid_reason="leg_gone",
                leg="return", kind="return"),
    ]))

    out = await tools.call(
        "archmap_processes", {"project": "Ярмарка", "process_id": PROC}, client
    )

    assert "⚠ связи нет" in out
    assert "⚠ связь без ответа" in out
    assert "связь удалена" not in out


async def test_непривязанный_участник_и_фрагменты_видны(
    client: ArchMapClient, api: FakeApi
) -> None:
    api.get(f"/processes/{PROC}", detail(
        scope_node_id=NODE, scope_name="Ярмарка / Заказы",
        fragments=[dump("FragmentOut", id=DOC, kind="alt", from_order=0, to_order=1,
                        guard="оплата прошла",
                        branches=[{"start_order": 1, "guard": "отказ"}])],
    ))

    out = await tools.call(
        "archmap_processes", {"project": "Ярмарка", "process_id": PROC}, client
    )

    assert "Область: Ярмарка / Заказы" in out
    assert "0. Покупатель · внешний" in out
    assert "1. Сервис заказов · не привязан к объекту" in out
    assert "alt шаги 0–1 «оплата прошла», ветвей ещё 1" in out


async def test_пустой_процесс_не_врёт_прочерками(
    client: ArchMapClient, api: FakeApi
) -> None:
    api.get(f"/processes/{PROC}", detail(participants=[], messages=[]))

    out = await tools.call(
        "archmap_processes", {"project": "Ярмарка", "process_id": PROC}, client
    )

    assert out.count("(нет)") == 2


async def test_процессов_нет_говорится_прямо(client: ArchMapClient, api: FakeApi) -> None:
    api.get("/processes", [])

    assert "процессов нет" in await tools.call(
        "archmap_processes", {"project": "Ярмарка"}, client
    )


async def test_чужой_процесс_отвечает_понятной_ошибкой(
    client: ArchMapClient, api: FakeApi
) -> None:
    api.routes[("GET", f"/processes/{PROC}")] = httpx.Response(
        404, json={"detail": "Процесс не найден"}
    )

    with pytest.raises(ArchMapError) as exc:
        await tools.call(
            "archmap_processes", {"project": "Ярмарка", "process_id": PROC}, client
        )

    assert "не найден" in str(exc.value)


# ── Каталог схем шага ────────────────────────────────────────────────────────

CATALOG_PATH = f"/processes/{PROC}/messages/{M1}/docs"
BIND_PATH = f"/processes/{PROC}/messages/{M1}"


def choice(**over: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "id": DOC, "node_id": NODE, "node_path": "Ярмарка / Заказы",
        "name": "POST /orders", "kind": "operation", "operation": "POST /orders",
        "described": True,
    }
    fields.update(over)
    return dump("DocChoiceOut", **fields)


def catalog(**over: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {"default_node_id": NODE, "docs": [choice()]}
    fields.update(over)
    return dump("MessageDocCatalog", **fields)


async def test_каталог_шага_метит_исполнителя_и_заглушки(
    client: ArchMapClient, api: FakeApi
) -> None:
    api.get(CATALOG_PATH, catalog(docs=[
        choice(),
        choice(id=M2, node_id=BUYER, node_path="Ярмарка / Склад", name="резерв",
               kind="worker", operation=None, described=False),
    ]))

    out = await tools.call(
        "archmap_step_docs",
        {"project": "Ярмарка", "process_id": PROC, "message_id": M1},
        client,
    )

    assert "ПОДХОДЯЩИЕ СХЕМЫ ЛОГИКИ (2)" in out
    assert "POST /orders (операция · POST /orders) · Ярмарка / Заказы [исполнитель]" in out
    assert "резерв (воркер) · Ярмарка / Склад [не описана]" in out
    assert f"id={DOC}" in out


async def test_пустой_каталог_говорит_что_описывать_нечем(
    client: ArchMapClient, api: FakeApi
) -> None:
    api.get(CATALOG_PATH, catalog(default_node_id=None, docs=[]))

    out = await tools.call(
        "archmap_step_docs",
        {"project": "Ярмарка", "process_id": PROC, "message_id": M1},
        client,
    )

    assert "Подходящих схем логики нет" in out
    assert "archmap_docs" in out


async def test_длинный_каталог_обрезан_с_честным_хвостом(
    client: ArchMapClient, api: FakeApi
) -> None:
    many = [
        choice(id=f"55555555-5555-5555-5555-{i:012d}", name=f"схема {i}")
        for i in range(1, 96)
    ]
    api.get(CATALOG_PATH, catalog(docs=many))

    out = await tools.call(
        "archmap_step_docs",
        {"project": "Ярмарка", "process_id": PROC, "message_id": M1},
        client,
    )

    assert "ПОДХОДЯЩИЕ СХЕМЫ ЛОГИКИ (95)" in out
    assert "и ещё 15 схем" in out


# ── Привязка ─────────────────────────────────────────────────────────────────

def bind_body(api: FakeApi) -> Any:
    """Тело PATCH глазами САМОГО бэкенда: сверяем не словарь, а схему входа."""
    payload = json.loads(api.calls[-1].content)
    return backend("schemas.process").MessageUpdate.model_validate(payload), payload


async def test_привязка_шлёт_только_doc_id_и_версию(
    client: ArchMapClient, api: FakeApi
) -> None:
    api.patch(BIND_PATH, message(doc_id=DOC, doc_node_id=NODE, doc_name="POST /orders",
                                 doc_node_path="Ярмарка / Заказы", version=4))

    out = await tools.call(
        "archmap_bind_step",
        {"project": "Ярмарка", "process_id": PROC, "message_id": M1,
         "doc_id": DOC, "base_version": 3},
        client,
    )

    body, raw = bind_body(api)
    # ⚠️ Лишний ключ здесь не безобиден: бэкенд применяет ПРИШЕДШИЕ поля
    # (exclude_unset), и случайный caption переписал бы подпись шага.
    assert set(raw) == {"doc_id", "base_version"}
    assert str(body.doc_id) == DOC and body.base_version == 3
    assert "→ схема «POST /orders» (Ярмарка / Заказы)" in out
    assert "version=4" in out


async def test_снятие_привязки_передаёт_настоящий_null(
    client: ArchMapClient, api: FakeApi
) -> None:
    """Пропуск ключа бэкенд читает как «не трогать» (exclude_unset), поэтому
    снятие обязано приехать явным null — иначе отвязка молча ничего не делает."""
    api.patch(BIND_PATH, message(version=5))

    out = await tools.call(
        "archmap_bind_step",
        {"project": "Ярмарка", "process_id": PROC, "message_id": M1,
         "doc_id": None, "base_version": 4},
        client,
    )

    body, raw = bind_body(api)
    assert raw["doc_id"] is None
    assert "doc_id" in body.model_fields_set and body.doc_id is None
    assert "· схема не привязана" in out


async def test_пустая_строка_тоже_снимает_привязку(
    client: ArchMapClient, api: FakeApi
) -> None:
    # Клиенты MCP охотно выбрасывают настоящий null из аргументов; без синонима
    # снятие стало бы невыразимым.
    api.patch(BIND_PATH, message(version=5))

    await tools.call(
        "archmap_bind_step",
        {"project": "Ярмарка", "process_id": PROC, "message_id": M1,
         "doc_id": "", "base_version": 4},
        client,
    )

    _, raw = bind_body(api)
    assert raw["doc_id"] is None


async def test_без_doc_id_привязка_не_ходит_на_сервер(
    client: ArchMapClient, api: FakeApi
) -> None:
    with pytest.raises(ArchMapError) as exc:
        await tools.call(
            "archmap_bind_step",
            {"project": "Ярмарка", "process_id": PROC, "message_id": M1,
             "base_version": 3},
            client,
        )

    assert "doc_id" in str(exc.value)
    assert all(c.method != "PATCH" for c in api.calls)


async def test_устаревшая_версия_шага_даёт_конфликт(
    client: ArchMapClient, api: FakeApi
) -> None:
    api.routes[("PATCH", BIND_PATH)] = httpx.Response(
        409, json={"detail": "Шаг изменён в другой сессии"}
    )

    with pytest.raises(ArchMapError) as exc:
        await tools.call(
            "archmap_bind_step",
            {"project": "Ярмарка", "process_id": PROC, "message_id": M1,
             "doc_id": DOC, "base_version": 1},
            client,
        )

    assert "Конфликт версий" in str(exc.value) and "Перечитайте" in str(exc.value)


# ── Процессы руками агента (0.16.0): проверка, запись, замена, текст ────────

TEXT = """sequenceDiagram
    participant Покупатель
    participant Заказы
    participant Касса
    Покупатель->>Заказы: создать заказ
    Заказы->>Касса: чек
    note over Заказы: лишнее
"""
KASSA = "33333333-3333-3333-3333-333333333339"


def imp(model: str, **fields: Any) -> dict[str, Any]:
    return getattr(backend("schemas.process_import"), model)(**fields).model_dump(mode="json")


def preview_reply(**over: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "name": "Оформление заказа",
        "participants": [
            {"alias": "Покупатель", "name": "Покупатель", "node_id": NODE,
             "candidates": [{"id": NODE, "name": "Покупатель", "parent_name": None}]},
            {"alias": "Заказы", "name": "Заказы", "node_id": None, "candidates": [
                {"id": ORDERS, "name": "Заказы", "parent_name": "Ярмарка"},
                {"id": M2, "name": "Заказы", "parent_name": "Плёнка"}]},
            {"alias": "Касса", "name": "Касса", "node_id": None, "candidates": []},
        ],
        "message_count": 2, "fragment_count": 0, "unsupported": ["note over Заказы: лишнее"],
        "doc_refs": 0,
        "steps": [
            {"order": 0, "from_name": "Покупатель", "to_name": "Заказы", "caption": "создать заказ",
             "status": "unbound", "doc_address": None, "doc_status": None},
            {"order": 1, "from_name": "Заказы", "to_name": "Касса", "caption": "чек",
             "status": "no_channel", "doc_address": "Ярмарка / Заказы / Нет", "doc_status": "unresolved"},
        ],
        "attached": 0, "dangling": 2, "self_messages": 0,
    }
    fields.update(over)
    return imp("ProcessImportPreview", **fields)


def result_reply(model: str = "ProcessImportResult", **over: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "process_id": PROC, "participants": 3, "unbound": 1, "messages": 2, "attached": 1,
        "dangling": 1, "self_messages": 0, "fragments": 0, "unsupported": [],
        "doc_linked": 0, "doc_unresolved": 1,
    }
    fields.update(over)
    return imp(model, **fields)


async def test_проверка_процесса_называет_выбор_и_шаги_без_связи(
    api: FakeApi, client: ArchMapClient
) -> None:
    api.post("/processes/import/preview", preview_reply())

    text = await tools.call(
        "archmap_process_preview", {"project": "Ярмарка", "text": TEXT, "name": "Оформление заказа"},
        client,
    )

    body = json.loads(api.calls[-1].content)
    backend("schemas.process_import").ProcessImportPreviewIn.model_validate(body)
    assert "overrides" not in body
    assert f"• Покупатель: объект «Покупатель»  id={NODE}" in text
    assert "объектов с таким именем несколько, выберите в mapping" in text
    assert f"«Заказы» в «Ярмарка» id={ORDERS}" in text
    assert "• Касса: объекта с таким именем нет, участник будет без объекта" in text
    assert "Шагов 2: на связях 0, внутренних 0, без связи 2." in text
    assert "  1. Покупатель → Заказы «создать заказ»: участник без объекта" in text
    assert "  2. Заказы → Касса «чек»: связи между объектами в эту сторону нет" in text
    assert "схема логики «Ярмарка / Заказы / Нет» не найдена" in text
    assert "НЕ РАЗОБРАНО" in text and "note over Заказы" in text


async def test_запись_процесса_собирает_сопоставление_целиком(
    api: FakeApi, client: ArchMapClient
) -> None:
    api.post("/processes/import/preview", preview_reply())
    api.post("/processes/import", result_reply())

    text = await tools.call(
        "archmap_process_apply",
        {"project": "Ярмарка", "text": TEXT, "mapping": {"Заказы": ORDERS, "Касса": ""}},
        client,
    )

    preview_body = json.loads(api.calls[-2].content)
    assert preview_body["overrides"] == {"Заказы": ORDERS, "Касса": None}
    body = json.loads(api.calls[-1].content)
    backend("schemas.process_import").ProcessImportApply.model_validate(body)
    # однозначное совпадение имени — от сервера, уточнения — от агента
    assert body["mapping"] == {"Покупатель": NODE, "Заказы": ORDERS, "Касса": None}
    assert f"создан процесс «Оформление заказа»  id={PROC}" in text
    assert "Участников 3, из них без объекта 1; фрагментов 0." in text
    assert "ШАГИ БЕЗ СВЯЗИ ИЛИ СХЕМЫ" in text
    assert "версия" not in text


async def test_замена_процесса_идёт_по_id_и_называет_версию(
    api: FakeApi, client: ArchMapClient
) -> None:
    # Без name превью называет процесс именем по умолчанию, а имя на деле остаётся прежним.
    api.post("/processes/import/preview", preview_reply(steps=[], dangling=0,
                                                         name="Импортированный процесс"))
    api.get(f"/processes/{PROC}", detail())
    api.post(f"/processes/{PROC}/import", result_reply(
        "ProcessReplaceResult", version_number=7, version_created=True))

    text = await tools.call(
        "archmap_process_apply", {"project": "Ярмарка", "text": TEXT, "process_id": PROC}, client
    )

    assert api.calls[-1].url.path.endswith(f"/processes/{PROC}/import")
    assert f"заменено содержимое процесса «Оформление заказа»  id={PROC}" in text
    assert "Перед заменой сохранена версия v7 всего проекта" in text


async def test_проверка_замены_называет_прежний_процесс(
    api: FakeApi, client: ArchMapClient
) -> None:
    api.post("/processes/import/preview", preview_reply())
    api.get(f"/processes/{PROC}", detail(name="Старый заказ"))

    text = await tools.call(
        "archmap_process_preview", {"project": "Ярмарка", "text": TEXT, "process_id": PROC}, client
    )

    assert "вместо содержимого процесса «Старый заказ»" in text


async def test_текст_процесса_в_mermaid_для_правки(api: FakeApi, client: ArchMapClient) -> None:
    api.get(f"/processes/{PROC}", detail())
    api.get(f"/processes/{PROC}/export", {"format": "mermaid", "content": "sequenceDiagram\n  A->>B: x\n"})

    text = await tools.call(
        "archmap_processes", {"project": "Ярмарка", "process_id": PROC, "mermaid": True}, client
    )

    assert text.startswith("Процесс «Оформление заказа» (проект «Ярмарка») в mermaid:")
    assert "```mermaid\nsequenceDiagram\n  A->>B: x\n```" in text


async def test_пустой_текст_процесса_отказ_до_запроса(api: FakeApi, client: ArchMapClient) -> None:
    with pytest.raises(ArchMapError, match="text пуст"):
        await tools.call("archmap_process_apply", {"project": "Ярмарка", "text": "  "}, client)
    assert not [c for c in api.calls if "/processes" in c.url.path]


# ── Связь шагу из нескольких подходящих (репорт агента 2026-12-01) ───────────

EDGES_PATH = f"/processes/{PROC}/messages/{M1}/edges"
E1 = "77777777-7777-7777-7777-777777777771"
E2 = "77777777-7777-7777-7777-777777777772"


def step_edge(**over: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "edge_id": E1, "source_path": "Ярмарка / Заказы / Публикатор", "target_path": "Ярмарка / Шина",
        "label": "заказ создан", "technology": "Kafka", "synchronous": False,
    }
    fields.update(over)
    return dump("StepEdgeOut", **fields)


async def test_шаг_без_выбранной_связи_говорит_чем_выбрать(
    client: ArchMapClient, api: FakeApi
) -> None:
    api.get(f"/processes/{PROC}", detail(messages=[
        message(valid=False, invalid_reason="not_chosen", edge_candidates=2, kind="async"),
        message(id=M2, order=1, edge_id=E2, valid=True, edge_candidates=2, kind="async",
                edge_source_path="Ярмарка / Заказы / Журнал", edge_target_path="Ярмарка / Шина",
                edge_label="отказ записан"),
    ]))

    out = await tools.call(
        "archmap_processes", {"project": "Ярмарка", "process_id": PROC}, client
    )

    assert "⚠ связь не выбрана · подходящих связей 2: выбрать archmap_step_docs" in out
    assert "связь «отказ записан» (Ярмарка / Заказы / Журнал → Ярмарка / Шина)" in out


async def test_каталог_шага_показывает_связи_на_выбор(
    client: ArchMapClient, api: FakeApi
) -> None:
    api.get(CATALOG_PATH, catalog())
    api.get(EDGES_PATH, [
        step_edge(),
        step_edge(edge_id=E2, source_path="Ярмарка / Заказы / Журнал", label="отказ записан"),
    ])

    out = await tools.call(
        "archmap_step_docs",
        {"project": "Ярмарка", "process_id": PROC, "message_id": M1},
        client,
    )

    assert "ПОДХОДЯЩИЕ СХЕМЫ ЛОГИКИ (1)" in out
    assert "ПОДХОДЯЩИЕ СВЯЗИ (2), выбор — archmap_bind_step с edge_id:" in out
    assert (
        f"«заказ создан» · Kafka (Ярмарка / Заказы / Публикатор → Ярмарка / Шина)  edge_id={E1}"
    ) in out
    assert f"«отказ записан» · Kafka (Ярмарка / Заказы / Журнал → Ярмарка / Шина)  edge_id={E2}" in out


async def test_каталог_шага_без_связей_и_у_старого_сервера(
    client: ArchMapClient, api: FakeApi
) -> None:
    api.get(CATALOG_PATH, catalog())
    api.get(EDGES_PATH, [])
    пусто = await tools.call(
        "archmap_step_docs", {"project": "Ярмарка", "process_id": PROC, "message_id": M1}, client
    )
    del api.routes[("GET", EDGES_PATH)]  # сервер до 2026-12: ручки нет, каталог схем остаётся
    старый = await tools.call(
        "archmap_step_docs", {"project": "Ярмарка", "process_id": PROC, "message_id": M1}, client
    )

    assert "ПОДХОДЯЩИХ СВЯЗЕЙ НЕТ" in пусто
    assert "ПОДХОДЯЩИЕ СХЕМЫ ЛОГИКИ (1)" in старый
    assert "Связи на выбор сервер не отдал" in старый


async def test_выбор_связи_шлёт_только_edge_id_и_версию(
    client: ArchMapClient, api: FakeApi
) -> None:
    api.patch(BIND_PATH, message(edge_id=E2, edge_candidates=2, kind="async", version=4,
                                 edge_source_path="Ярмарка / Заказы / Журнал",
                                 edge_target_path="Ярмарка / Шина", edge_label="отказ записан"))

    out = await tools.call(
        "archmap_bind_step",
        {"project": "Ярмарка", "process_id": PROC, "message_id": M1,
         "edge_id": E2, "base_version": 3},
        client,
    )

    body, raw = bind_body(api)
    # Привязку к схеме не трогаем: doc_id не передан — ключа в теле нет.
    assert set(raw) == {"edge_id", "base_version"}
    assert str(body.edge_id) == E2 and "doc_id" not in body.model_fields_set
    assert "связь «отказ записан» (Ярмарка / Заказы / Журнал → Ярмарка / Шина)" in out
    assert "version=4" in out


async def test_связь_и_схема_привязываются_одним_вызовом(
    client: ArchMapClient, api: FakeApi
) -> None:
    api.patch(BIND_PATH, message(edge_id=E1, doc_id=DOC, version=4))

    await tools.call(
        "archmap_bind_step",
        {"project": "Ярмарка", "process_id": PROC, "message_id": M1,
         "edge_id": E1, "doc_id": DOC, "base_version": 3},
        client,
    )

    _, raw = bind_body(api)
    assert set(raw) == {"edge_id", "doc_id", "base_version"}


async def test_проверка_и_запись_называют_выбранную_связь_которая_не_нашлась(
    api: FakeApi, client: ArchMapClient
) -> None:
    """Строка «%% archmap-edge:» не нашла связи среди подходящих шагу: агент видит её до
    записи и число после, а шаг с несколькими связями получает совет, чем выбрать."""
    steps = [
        {"order": 0, "from_name": "Заказы", "to_name": "Шина", "caption": "публикует",
         "status": "ambiguous", "doc_address": None, "doc_status": None,
         "edge_address": "Ярмарка / Заказы → Шина · старая", "edge_status": "unresolved"},
    ]
    api.post("/processes/import/preview", preview_reply(steps=steps, dangling=1))
    api.post("/processes/import", result_reply(edge_linked=0, edge_unresolved=1))

    preview = await tools.call(
        "archmap_process_preview", {"project": "Ярмарка", "text": TEXT, "name": "Публикация"}, client
    )
    result = await tools.call(
        "archmap_process_apply", {"project": "Ярмарка", "text": TEXT, "name": "Публикация"}, client
    )

    assert "«публикует»: подходящих связей несколько: после записи выберите связь шагу" in preview
    assert "связь «Ярмарка / Заказы → Шина · старая» не найдена среди подходящих шагу" in preview
    assert "Выбранных связей: 0, не найдено 1." in result
