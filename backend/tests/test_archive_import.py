"""Архив знания через ЕДИНЫЙ ввоз (docs/plan-unified-import.md, Ф2в).

Главная гарантия — ПОЛНЫЙ КРУГ: build_archive → build_unified_plan +
apply_unified_plan воспроизводит все категории знания (C4 с якорями и типом канала,
доки с заглушками, спецификации, БД, каналы, конфигурация, процессы с привязками шагов).
Архив здесь — НАСТОЯЩИЙ, собранный экспортёром: синтетические архивы соседнего
теста проверяют логику ввоза, а этот — что формат экспорта и формат ввоза сходятся.

Отдельного одноархивного пути (POST /projects/import-archive, import_archive) больше
нет — он поглощён единым ввозом, где архив просто один из N входов. Частичные
промахи едут видимой деградацией в замечаниях, кривой архив — отказом без создания
проекта.
"""

import io
import uuid
import zipfile

import pytest
from conftest import ensure_architect, ensure_project, typed

from app.archive_export import build_archive
from app.models.broker_channel import BrokerChannel
from app.models.business_process import BusinessProcess
from app.models.config_param import ConfigParam
from app.models.db_column import DbColumn
from app.models.db_table import DbTable
from app.models.deployment_instance import DeploymentInstance
from app.models.deployment_site import DeploymentSite
from app.models.edge import Edge
from app.models.node import Node
from app.models.node_doc import NodeDoc
from app.models.process_message import ProcessMessage
from app.models.process_participant import ProcessParticipant
from app.models.project import Project
from app.unified_apply import apply_unified_plan
from app.unified_import import UnifiedImportError, build_unified_plan


def _ввоз(db, архив: bytes, имя: str | None = None):
    """Архив единственным входом единого ввоза — ровно то, что делает окно создания
    проекта, когда пользователь принёс один zip и не спорил ни с чем."""
    план = build_unified_plan([("archive.zip", архив)])
    проект, отчёт = apply_unified_plan(db, план, {}, имя, None, ensure_architect(db).id)
    return план, проект, отчёт


def _полигон(db) -> Project:
    """Проект со всеми категориями знания (тот же состав, что у теста сборки)."""
    проект = ensure_project(db)
    проект.description = "полигон архива"
    ярмарка = Node(id=uuid.uuid4(), name="Ярмарка", project_id=проект.id)
    db.add(ярмарка)
    db.flush()
    orders = Node(id=uuid.uuid4(), name="orders", project_id=проект.id,
                  parent_id=ярмарка.id, openapi_spec="openapi: 3.0.3\npaths: {}\n",
                  source_ref="git:github.com/shop/orders")
    kafka = Node(id=uuid.uuid4(), name="Kafka", project_id=проект.id,
                 parent_id=ярмарка.id, shape="broker")
    база = Node(id=uuid.uuid4(), name="Каталог-БД", project_id=проект.id,
                parent_id=ярмарка.id, shape="database")
    db.add_all([orders, kafka, база])
    db.flush()
    db.add(Edge(id=uuid.uuid4(), project_id=проект.id, source_id=orders.id,
                target_id=kafka.id, channel="orders.created", is_synchronous=False))
    схема = NodeDoc(id=uuid.uuid4(), node_id=orders.id, name="POST /orders",
                    kind="operation", operation="POST /orders",
                    content="graph TD\n  A --> B\n")
    заглушка = NodeDoc(id=uuid.uuid4(), node_id=orders.id, name="GET /health",
                       kind="operation", operation="GET /health", content="")
    db.add_all([схема, заглушка])
    t = DbTable(id=uuid.uuid4(), node_id=база.id, name="orders", schema_name="public")
    db.add(t)
    db.flush()
    db.add(DbColumn(id=uuid.uuid4(), table_id=t.id, name="id", type="uuid",
                    nullable=False, is_primary_key=True, order=0))
    db.add(BrokerChannel(id=uuid.uuid4(), node_id=kafka.id, name="orders.created",
                         group_name="shop", kind="topic", partition_key="",
                         delivery="at-least-once", retention=""))
    db.add(ConfigParam(id=uuid.uuid4(), node_id=orders.id, name="TIMEOUT_MS",
                       value_type="int", required=False, default_value="5000"))
    процесс = BusinessProcess(id=uuid.uuid4(), name="Оформление", project_id=проект.id)
    db.add(процесс)
    db.flush()
    участник = ProcessParticipant(id=uuid.uuid4(), process_id=процесс.id,
                                  node_id=orders.id, name="orders", order=0)
    db.add(участник)
    db.flush()
    db.add(ProcessMessage(id=uuid.uuid4(), process_id=процесс.id, order=0,
                          edge_id=None, leg="forward", doc_id=схема.id,
                          from_participant_id=участник.id, to_participant_id=участник.id,
                          caption="оформить"))
    typed(db, проект.id)
    db.commit()
    return проект


def test_полный_круг_архива(db):
    исходный = _полигон(db)
    архив = build_archive(db, исходный)

    план, новый, отчёт = _ввоз(db, архив)
    db.commit()

    assert план.ok and план.conflicts == []
    assert отчёт.warnings == []
    # Имя и описание — из манифеста: вход единственный и архив (П3).
    assert (новый.name, новый.description) == (исходный.name, "полигон архива")
    # C4: узлы с якорем, связь с каналом и явным типом.
    узлы = {n.name: n for n in db.query(Node).filter(Node.project_id == новый.id)}
    assert len(узлы) == 4 and отчёт.nodes == 4 and отчёт.edges == 1
    assert узлы["orders"].source_ref == "git:github.com/shop/orders"
    [связь] = db.query(Edge).filter(Edge.project_id == новый.id).all()
    assert (связь.channel, связь.is_synchronous) == ("orders.created", False)
    # Доки: обе схемы, заглушка ОСТАЛАСЬ заглушкой (тело без шапки — Д4).
    доки = {d.name: d for d in db.query(NodeDoc).filter(NodeDoc.node_id == узлы["orders"].id)}
    assert отчёт.docs_created == 2 and set(доки) == {"POST /orders", "GET /health"}
    assert доки["POST /orders"].described and доки["POST /orders"].content == "graph TD\n  A --> B\n"
    assert not доки["GET /health"].described
    # Спека — байт-в-байт исходная (адресный комментарий снят при импорте).
    assert отчёт.specs_applied == 1
    assert узлы["orders"].openapi_spec == "openapi: 3.0.3\npaths: {}\n"
    # Семьи фактов — родными приёмниками.
    assert отчёт.db is not None and отчёт.db.tables_written == 1
    assert отчёт.channels is not None and отчёт.channels.errors == []
    assert отчёт.config is not None and отчёт.config.errors == []
    [таблица] = db.query(DbTable).join(Node, Node.id == DbTable.node_id).filter(
        Node.project_id == новый.id).all()
    assert (таблица.name, таблица.schema_name) == ("orders", "public")
    [канал] = db.query(BrokerChannel).join(Node, Node.id == BrokerChannel.node_id).filter(
        Node.project_id == новый.id).all()
    assert (канал.name, канал.group_name, канал.delivery) == (
        "orders.created", "shop", "at-least-once")
    [параметр] = db.query(ConfigParam).join(Node, Node.id == ConfigParam.node_id).filter(
        Node.project_id == новый.id).all()
    assert (параметр.name, параметр.default_value) == ("TIMEOUT_MS", "5000")
    # Процесс: имя из манифеста, шаг привязан к схеме НОВОГО проекта (archmap-doc).
    [процесс] = db.query(BusinessProcess).filter(BusinessProcess.project_id == новый.id).all()
    assert процесс.name == "Оформление"
    [итог] = отчёт.processes
    assert (итог.messages, итог.doc_linked, итог.doc_unresolved) == (1, 1, 0)
    [шаг] = db.query(ProcessMessage).filter(ProcessMessage.process_id == процесс.id).all()
    assert шаг.doc_id == доки["POST /orders"].id


def test_круг_архива_несёт_элемент_архитектуры(db):
    """Элемент архитектуры едет в c4.yaml архива (это экспорт) и обратно разбором —
    ARCHIVE_FORMAT прежний (Р29): после круга значения на месте, и архив нового
    проекта несёт тот же c4.yaml байт-в-байт."""
    исходный = _полигон(db)
    узлы_исходного = {n.name: n for n in db.query(Node).filter(Node.project_id == исходный.id)}
    узлы_исходного["Ярмарка"].element = "system"
    узлы_исходного["orders"].element = "container"  # лист-сервис: намерение (Р3)
    db.commit()
    архив = build_archive(db, исходный)

    план, новый, отчёт = _ввоз(db, архив)
    db.commit()

    assert план.ok and отчёт.warnings == []
    узлы = {n.name: n for n in db.query(Node).filter(Node.project_id == новый.id)}
    assert {name: n.element for name, n in узлы.items()} == {
        "Ярмарка": "system", "orders": "container", "Kafka": None, "Каталог-БД": None,
    }

    def c4(данные: bytes) -> bytes:
        with zipfile.ZipFile(io.BytesIO(данные)) as z:
            return z.read("c4.yaml")

    assert c4(build_archive(db, новый)) == c4(архив)
    assert b"  element: system\n" in c4(архив)


def test_круг_архива_несёт_пустую_систему(db):
    """Пустая система (Р39) — лист-сервис с «система» — едет архивом и обратно: значение
    на месте, c4.yaml нового проекта байт-в-байт тот же."""
    исходный = _полигон(db)
    узлы_исходного = {n.name: n for n in db.query(Node).filter(Node.project_id == исходный.id)}
    узлы_исходного["orders"].element = "system"
    db.commit()
    архив = build_archive(db, исходный)

    план, новый, отчёт = _ввоз(db, архив)
    db.commit()

    assert план.ok and отчёт.warnings == []
    узлы = {n.name: n for n in db.query(Node).filter(Node.project_id == новый.id)}
    assert узлы["orders"].element == "system"

    def c4(данные: bytes) -> bytes:
        with zipfile.ZipFile(io.BytesIO(данные)) as z:
            return z.read("c4.yaml")

    assert c4(build_archive(db, новый)) == c4(архив)


def test_кривой_zip_не_создаёт_проекта(db):
    было = db.query(Project).count()
    # Магия zip есть, содержимого нет — вход разбирается как архив и падает на нём.
    план = build_unified_plan([("a.zip", b"PK\x03\x04musor")])

    assert not план.ok
    assert план.errors == ["файл 1: Файл не читается как zip-архив"]
    with pytest.raises(UnifiedImportError, match="Изменения не удалось применить"):
        apply_unified_plan(db, план, {}, "П", None, ensure_architect(db).id)
    assert db.query(Project).count() == было


def test_архив_нового_формата_отклоняется(db):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("manifest.yaml", "archmap-archive: 99\ncontents: {}\n")

    план = build_unified_plan([("a.zip", buf.getvalue())])

    assert not план.ok
    [ошибка] = план.errors
    assert ошибка.startswith("файл 1: ") and "Обновите ArchMap" in ошибка


def test_неразрешённый_адрес_дока_уходит_в_замечания(db):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("manifest.yaml", (
            "archmap-archive: 1\n"
            "project: {name: Хвост}\n"
            "contents:\n  c4: c4.yaml\n  docs: [docs/x.mmd]\n"
        ))
        zf.writestr("c4.yaml", "nodes:\n  - name: orders\n")
        zf.writestr("docs/x.mmd", "%% archmap-name: Схема\n%% archmap-node: Нет такого\ngraph TD\n A\n")

    _, новый, отчёт = _ввоз(db, buf.getvalue(), "Переименован")
    db.commit()

    # Проект создан (переименование параметром работает), схема честно пропущена —
    # замечание входа доехало до отчёта, а не потерялось между превью и применением.
    assert новый.name == "Переименован"
    assert отчёт.docs_created == 0
    assert any("Нет такого" in w for w in отчёт.warnings)


def test_архив_с_площадками_применяется(db):
    """Площадки и размещение едут разделом deployment в c4.yaml архива: вложенность,
    вид, технология, описание, пустая площадка и размещение объектов возвращаются как
    были (единственный объект Витрины стоит в кластере — экспорт пишет sites у неё,
    ввоз раздаёт объекту)."""
    проект = ensure_project(db)
    витрина = Node(id=uuid.uuid4(), name="Витрина", project_id=проект.id)
    api = Node(id=uuid.uuid4(), name="API", project_id=проект.id, parent_id=витрина.id)
    db.add_all([витрина, api])
    облако = DeploymentSite(id=uuid.uuid4(), project_id=проект.id, name="Облако", kind="cloud",
                            technology="Yandex Cloud")
    db.add(облако)
    db.flush()
    кластер = DeploymentSite(id=uuid.uuid4(), project_id=проект.id, name="Кластер prod",
                             kind="kubernetes", description="прод", parent_id=облако.id)
    стойка = DeploymentSite(id=uuid.uuid4(), project_id=проект.id, name="Стойка")
    db.add_all([кластер, стойка])
    db.flush()
    db.add(DeploymentInstance(project_id=проект.id, node_id=api.id, site_id=кластер.id))
    typed(db, проект.id)
    db.commit()

    план, новый, _ = _ввоз(db, build_archive(db, проект), "Копия")
    db.commit()

    assert план.counts.sites == 3
    площадки = {
        s.id: s for s in db.query(DeploymentSite).filter(DeploymentSite.project_id == новый.id)
    }
    по_имени = {s.name: s for s in площадки.values()}
    assert {
        (s.name, s.kind, s.technology, s.description,
         площадки[s.parent_id].name if s.parent_id else None)
        for s in площадки.values()
    } == {
        ("Облако", "cloud", "Yandex Cloud", None, None),
        ("Кластер prod", "kubernetes", None, "прод", "Облако"),
        ("Стойка", "other", None, None, None),
    }
    узлы = {n.id: n.name for n in db.query(Node).filter(Node.project_id == новый.id)}
    assert {
        (узлы[i.node_id], площадки[i.site_id].name)
        for i in db.query(DeploymentInstance).filter(DeploymentInstance.project_id == новый.id)
    } == {("API", "Кластер prod")}
    assert по_имени["Кластер prod"].parent_id == по_имени["Облако"].id


def test_круг_архива_несёт_связь_выбранную_шагу(db):
    """Шаг, которому выбрали одну из двух подходящих связей, после выгрузки и ввоза
    архива стоит на той же связи (раньше ввоз оставлял его без связи: сам он встаёт
    только на единственную)."""
    проект = ensure_project(db)
    a = Node(id=uuid.uuid4(), name="A", project_id=проект.id)
    db.add(a)
    db.flush()
    a1 = Node(id=uuid.uuid4(), name="A1", project_id=проект.id, parent_id=a.id)
    a2 = Node(id=uuid.uuid4(), name="A2", project_id=проект.id, parent_id=a.id)
    m = Node(id=uuid.uuid4(), name="M", project_id=проект.id, shape="broker")
    db.add_all([a1, a2, m])
    db.flush()
    db.add(Edge(id=uuid.uuid4(), project_id=проект.id, source_id=a1.id, target_id=m.id,
                label="пишет X", is_synchronous=False))
    y = Edge(id=uuid.uuid4(), project_id=проект.id, source_id=a2.id, target_id=m.id,
             label="пишет Y", is_synchronous=False)
    db.add(y)
    процесс = BusinessProcess(id=uuid.uuid4(), name="Публикация", project_id=проект.id)
    db.add(процесс)
    db.flush()
    pa = ProcessParticipant(id=uuid.uuid4(), process_id=процесс.id, node_id=a.id, name="A", order=0)
    pm = ProcessParticipant(id=uuid.uuid4(), process_id=процесс.id, node_id=m.id, name="M", order=1)
    db.add_all([pa, pm])
    db.flush()
    db.add(ProcessMessage(id=uuid.uuid4(), process_id=процесс.id, order=0, edge_id=y.id,
                          leg="forward", from_participant_id=pa.id, to_participant_id=pm.id,
                          caption="публикует"))
    typed(db, проект.id)
    db.commit()

    _, новый, отчёт = _ввоз(db, build_archive(db, проект))
    db.commit()

    [итог] = отчёт.processes
    assert (итог.attached, итог.dangling, итог.edge_linked) == (1, 0, 1)
    [шаг] = db.query(ProcessMessage).join(
        BusinessProcess, BusinessProcess.id == ProcessMessage.process_id
    ).filter(BusinessProcess.project_id == новый.id).all()
    связь = db.get(Edge, шаг.edge_id)
    assert связь is not None and связь.label == "пишет Y" and связь.project_id == новый.id
