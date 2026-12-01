// Фасад типов контракта. Источник правды — бэкенд: интерфейсы ниже сгенерированы
// из OpenAPI в ./api.gen.ts (npm run gen:api) и здесь лишь переименованы в
// привычные фронту имена-алиасы. Менять контракт — правкой Pydantic-схем +
// перегенерацией, НЕ здесь. Рукописным остаётся только чисто фронтовое
// (canHaveChildren); NodeShape, EdgePoint и UserRole выводятся из генерата.
import type { components, operations } from "./api.gen";

type Schemas = components["schemas"];
// Параметры ручек (query) генерируются отдельно от схем — берём их отсюда.
type Operations = operations;

// C4-формы узла — выводим из сгенерированного контракта (Literal на бэке).
export type NodeShape = Schemas["NodeResponse"]["shape"];

// Статус жизненного цикла узла (as-is/to-be/deprecated) — Literal из контракта.
export type NodeStatus = Schemas["NodeResponse"]["status"];

// Статус СТРАНИЦЫ объекта («в работе» / «согласовано») — не жизненный цикл выше.
// У листа хранится (approval), у контейнера вычисляется по детям (approval_effective).
export type NodeApproval = Schemas["NodeResponse"]["approval"];

// Элемент архитектуры (эпик «Элемент архитектуры», docs/plan-c4-elements.md): хранимое
// значение узла — система или контейнер; «не задан» (null) в алиас не входит.
export type NodeElement = NonNullable<Schemas["NodeResponse"]["element"]>;

// Узел-контейнер (можно «провалиться» внутрь и заводить детей) — ТОЛЬКО сервис.
// БД, брокер и пользователь — атомарные: drill-down/контекст внутрь не ведёт,
// детей у них не заводим, на схеме они не «зона входа» для сквозной связи.
export const canHaveChildren = (shape: NodeShape): boolean => shape === "service";

// Вид узла по вложенности — ОДНА точка решения «узел с детьми или лист» для фронта
// (эпик «Элемент архитектуры», docs/plan-c4-elements.md, Ф0). group — сервис с детьми:
// в сегодняшнем интерфейсе «контейнер» (вход на слой, глиф с крышкой, сводная
// технология и документация детей); leaf — всё остальное. База или брокер с детьми
// (данные до проверки формы родителя на сервере) — лист: детей у них быть не должно.
// После эпика элемент узла (система, контейнер, компонент) приходит с сервера готовым;
// точки решения, которые зависят от элемента, а не только от вложенности, переходят на
// него отсюда — поэтому сами has_children они не спрашивают.
export type NodeNesting = "group" | "leaf";
export const nodeNesting = (node: Pick<Node, "shape" | "has_children">): NodeNesting =>
  canHaveChildren(node.shape) && node.has_children ? "group" : "leaf";

// Вид узла для глифа (дерево, шапка страницы, инспекторы; Ф8 эпика «Элемент
// архитектуры»): вложенность из nodeNesting и элемент с сервера. Система — узел с детьми
// без явного «контейнер» (норма эпика) и пустая система (сервис-лист, который сервер
// читает системой, Р39 раздела 13 docs/plan-c4-elements.md); составной компонент — узел
// с детьми внутри контейнера; leaf — всё остальное без вложенных (глиф своей формы).
export type TreeNesting = "leaf" | "system" | "container" | "component";
export const treeNesting = (node: Pick<Node, "shape" | "has_children" | "element_effective">): TreeNesting => {
  if (nodeNesting(node) === "leaf") {
    return node.shape === "service" && node.element_effective === "system" ? "system" : "leaf";
  }
  if (node.element_effective === "container") return "container";
  if (node.element_effective === "component") return "component";
  return "system";
};

// Какая документация уместна форме узла (docs/plan-db-docs.md §1). Логика (mermaid)
// и OpenAPI — артефакты СЕРВИСА: они описывают его код и его API. У базы данных ни
// того, ни другого не бывает — её «контракт» это СТРУКТУРА (таблицы/колонки); промпт
// агента это правило проговаривает давно («у узла без собственного HTTP API спеки нет
// вовсе»), а страница объекта до 2026-08-12 всё равно предлагала слоты под них.
// У брокера «контракт» свой — КАНАЛЫ с полями сообщений (docs/plan-broker-docs.md).
// Конфигурация (переменные окружения, флаги) — тоже артефакт СЕРВИСА, как логика и
// спека: у базы и брокера свои настройки бывают, но ArchMap описывает свои сервисы, а
// инфраструктуру — чёрным ящиком с контрактом (docs/plan-config-docs.md §4).
export interface ShapeDocs {
  logic: boolean;
  spec: boolean;
  structure: boolean;
  channels: boolean;
  config: boolean;
}
export const shapeDocs = (shape: NodeShape): ShapeDocs => ({
  logic: shape === "service",
  spec: shape === "service",
  structure: shape === "database",
  channels: shape === "broker",
  config: shape === "service",
});

// Проект — изолированная схема. Мета (счётчики/редактор/даты) считается бэком.
export type Project = Schemas["ProjectResponse"];
export type ProjectCreate = Schemas["ProjectCreate"];
export type ProjectUpdate = Schemas["ProjectUpdate"];
export type ProjectPreview = Schemas["ProjectPreview"];
// Доступ к проекту (docs/tasks/project-access.md): роль в проекте решает права
// ВНУТРИ него; глобальная роль architect/viewer — право создавать проекты и быть
// в них владельцем или редактором (viewer — только читатель).
export type ProjectRole = Project["my_role"];
export type ProjectMember = Schemas["ProjectMemberOut"];
// Пользователь в выборе участника: только id и логин (GET /users).
export type UserBrief = Schemas["UserBrief"];

// Отчёт импорта архива знания (zip): счётчики категорий + родные отчёты семей.
export type ArchiveImportResult = Schemas["ArchiveImportResult"];
// Сводка dry-run импорта YAML и промпт «Из репозитория».
export type ImportPreviewOut = Schemas["ImportPreviewOut"];
export type ImportPromptOut = Schemas["ImportPromptOut"];

// Единый ввоз (docs/plan-unified-import.md): N входов ЛЮБОГО типа (YAML C4 и/или
// zip-архив знания) одной панелью. Сводка = C4-часть прежним ImportPreviewOut +
// счётчики семей фактов + СПОРЫ о телах (доки-тёзки, две спеки, параметр с другим
// дефолтом) — их рассуживает пользователь, выбирая кандидата в превью.
export type UnifiedPreviewOut = Schemas["UnifiedPreviewOut"];
export type FamilyConflictOut = Schemas["FamilyConflictOut"];
export type UnifiedFamilyCountsOut = Schemas["UnifiedFamilyCountsOut"];
// Остаток слияния (Ф-E, docs/plan-byoa-quality.md): то, что мердж решить не может,
// приезжает в обоих превью СТРУКТУРОЙ — по ней фронт задаёт вопросы («Без ваших
// решений не объединить»), а ответы уезжают применению полем decisions.
export type RemainderOut = Schemas["RemainderOut"];
export type RemainderCandidateOut = Schemas["RemainderCandidateOut"];
export type FieldDisputeOut = Schemas["FieldDisputeOut"];
export type ContainerEdgeOut = Schemas["ContainerEdgeOut"];
export type ComponentOut = Schemas["ComponentOut"];
export type IsolatedGroupOut = Schemas["IsolatedGroupOut"];
export type FuzzyPairOut = Schemas["FuzzyPairOut"];
export type UnfixableOut = Schemas["UnfixableOut"];
// Догрузка архивов к ЖИВОМУ проекту (Ф3/Ф4 того же плана): дифф-превью («что
// появится, о чём спор» + пара базовых курсоров-fence) и отчёт применения
// («сколько записей тронуто» + родные отчёты семей).
export type IntoPreviewOut = Schemas["IntoPreviewOut"];
export type IntoApplyOut = Schemas["IntoApplyOut"];

// Вариант BYOA-промпта, общий для всех четырёх промпт-ручек: строительный
// (дефолт, прежний байт-в-байт), оркестраторная обёртка с аудитом вторым
// агентом-скептиком и отдельный промпт аудита. Литерал ВЫВОДИМ из генерата —
// значения контракта руками не переписываем.
export type PromptVariant = NonNullable<
  NonNullable<Operations["data_prompt_api_v1_data_import_prompt_get"]["parameters"]["query"]>["variant"]
>;

// Синхронизация живого проекта со свежим прогоном агента (docs/plan-arch-sync.md):
// dry-run плана и отчёт применения.
// Пара участников, между которыми есть плечо канала (индикация в композиторе).
export type MessageDirection = Schemas["DirectionOut"];
export type SyncPreviewOut = Schemas["SyncPreviewOut"];
// «Принять переход»: план стал фактом (новое → существующее, выводимое → удалить).
export type TransitionPreview = Schemas["TransitionPreviewOut"];
export type TransitionApplyOut = Schemas["TransitionApplyOut"];
export type SyncApplyOut = Schemas["SyncApplyOut"];
// Что синку разрешено трогать — поля политик формы применения (дефолты — на бэке).
export type SyncPolicies = Pick<
  Schemas["SyncApplyIn"],
  "update_descriptions" | "update_names" | "sync_components" | "mark_missing_deprecated" | "restore_returned"
>;
export type SyncNodeAction = Schemas["SyncNodeActionOut"];
export type SyncEdgeAction = Schemas["SyncEdgeActionOut"];

export type Node = Schemas["NodeResponse"];

// Порядок узлов-сиблингов в дереве: РАНГ ФОРМЫ — сервисы с детьми (ядро системы),
// затем атомарные сервисы, затем БД, брокеры и персоны (без разделов — одним
// списком). Внутри ранга — ВНУТРЕННИЕ раньше внешних (по собственному is_external
// узла), при равенстве — по алфавиту. child_count считает бэкенд
// (_mark_has_children). Наследуется на всех уровнях дерева.
const siblingRank = (n: Node): number =>
  nodeNesting(n) === "group" ? 0
  : n.shape === "service" ? 1
  : n.shape === "database" ? 2
  : n.shape === "broker" ? 3
  : 4; // person

export const compareByRank = (a: Node, b: Node): number =>
  siblingRank(a) - siblingRank(b) ||
  Number(a.is_external) - Number(b.is_external) ||
  a.name.localeCompare(b.name);

export type NodeCreate = Schemas["NodeCreate"];
export type NodeUpdate = Schemas["NodeUpdate"];

// ЯКОРЬ узла — чем ArchMap опознаёт объект при обновлениях из кода (импорт,
// слияние репозиториев, догрузка архивов, синк). Видов ровно два и они
// взаимоисключающи: код (repo + необязательный path) и имя зависимости (host).
// В ответе сервера заполнена ровно одна сторона; в запросе прислать обе — 422.
export type NodeSource = Schemas["NodeSource"];
// Ответ dry-run проверки якоря: что запишется, если сохранить форму как есть.
export type AnchorPreviewOut = Schemas["AnchorPreviewOut"];

// Именованные схемы логики узла (node_docs): мета едет в Node.docs, полный док
// (с контентом) — лениво GET-ом при открытии оверлея «Логика».
export type NodeDoc = Schemas["NodeDocResponse"];
export type NodeDocMeta = Schemas["NodeDocMeta"];
export type NodeDocKind = NodeDocMeta["kind"];
export type NodeDocCreate = Schemas["NodeDocCreate"];
export type NodeDocUpdate = Schemas["NodeDocUpdate"];

export type DistributeDocsIn = Schemas["DistributeDocsIn"];
export type DistributeDocsOut = Schemas["DistributeDocsOut"];
// Превью «Перенести документацию»: своя документация узла и получатели с флагами по
// семьям фактов — отбор считает сервер (app/facts_transfer).
export type TransferDocsPreview = Schemas["TransferDocsPreview"];
export type TransferReceiver = Schemas["TransferReceiverOut"];
// «Собрать с компонентов» (Р19 эпика элементов): превью, вход и отчёт.
export type CollectFactsPreview = Schemas["CollectFactsPreview"];
export type CollectFactsIn = Schemas["CollectFactsIn"];
export type CollectFactsOut = Schemas["CollectFactsOut"];

// Последствия смены элемента архитектуры или переноса узла (Р18): что переедет на
// площадках и чья документация останется на месте.
export type ElementChangePreview = Schemas["ElementChangePreview"];
export type PlacementRowOut = Schemas["PlacementRowOut"];

// Дозаливка доков от ИИ-агента: отчёт превью/применения пакета archmap-docs.
export type DocsImportReport = Schemas["DocsImportReport"];
// Файл пакета агента (имя и текст) и правка строки превью (имя, вид, объект схемы).
export type DocsFile = Schemas["DocsFileIn"];
export type DocsOverride = Schemas["DocsOverrideIn"];

// Точка ортогональной ломаной стрелки в координатах графа (чисто фронтовое:
// авто-маршруты роутера; в контракте геометрии стрелок больше нет).
export type EdgePoint = { x: number; y: number };

// Геометрия одного объекта раскладки на виде (единое хранилище view_layout):
// x/y — позиция (own-on-first-render), expanded — раскрытие контейнера. Ручной
// слой стрелок (пучки "b:…" с хэндлами/изломами/label_t) удалён 2026-07-09.
export type ViewLayoutPayload = Schemas["ViewLayoutPayload"];
// Ответ записи раскладки: новая версия вида (fence) + курсор проекта (поллинг).
export type ViewLayoutResult = Schemas["ViewLayoutResult"];
// Лёгкий опрос свежести (поллинг этапа 1): версия вида + курсор проекта.
export type ViewState = Schemas["ViewStateResponse"];
// Раскладка вида целиком: item_id → payload (как отдаёт GraphResponse.layout).
export type ViewLayout = Record<string, ViewLayoutPayload>;
// Владеемая позиция сущности на виде (внутренний формат модулей раскладки:
// кольца/разведение/keep-out). Производится конвейером из ViewLayout.
export type LevelPos = { pos_x: number; pos_y: number };

// ── Схема развёртывания (docs/tasks/deployment-view.md) ──────────────────────
// Вид площадки (облако, кластер, ВМ, физический сервер, другое) — Literal контракта.
export type SiteKind = Schemas["SiteOut"]["kind"];
// Площадка (плоско, дерево — по parent_id; instance_count — экземпляры контейнеров на ней),
// создание и частичная правка с CAS.
export type SiteOut = Schemas["SiteOut"];
export type SiteCreate = Schemas["SiteCreate"];
export type SiteUpdate = Schemas["SiteUpdate"];
// Размещение набором: каждому объекту ровно site_ids; контейнер — целиком (набор
// получает каждый объект внутри).
export type PlacementsIn = Schemas["PlacementsIn"];
// Граф холста «Развёртывание»: площадки, поддерево уровня с размещением (instances —
// площадки объекта; у контейнера — где стоят все его объекты), сырые связи, раскладка deploy:….
export type DeploymentGraph = Schemas["DeploymentGraph"];
export type DeploymentNode = Schemas["DeploymentNodeOut"];

export type Edge = Schemas["EdgeResponse"];
export type EdgeUpdate = Schemas["EdgeUpdate"];
export type EdgeCreate = Schemas["EdgeCreate"];

// Ребро в конвейере раскладки. После смерти ручного слоя (2026-07-09) геометрии
// на рёбрах нет вовсе — алиас оставлен, чтобы сигнатуры модулей раскладки
// читались как «ребро уровня в раскладке», а не «сырое ребро БД».
export type LayoutEdge = Edge;

export type AncestorRef = Schemas["AncestorRef"];
// Инфо о конце ребра, не являющемся локальным узлом уровня (реестр endpoints
// графа): и внешние концы (гости), и глубокие внутри поддерева. Имя типа
// историческое — контекст-эндпоинт отдаёт той же схемой своих «соседей».
export type GhostNode = Schemas["GhostNodeResponse"];

// Ребро в стейте уровня: EdgeResponse-подобное (source_id/target_id — РЕАЛЬНЫЕ
// концы, R2) плюс синтезируемые original_* — те же реальные концы с именами для
// деталей связи. Поля original_* остаются в типе ради панели EdgeInspector;
// заполняются из реестра endpoints (toLevelEdges в pageSchema.ts).
export type LevelEdge = Edge & {
  original_source_id: string;
  original_target_id: string;
  original_source_name: string;
  original_target_name: string;
};
export type GraphResponse = Schemas["GraphResponse"];
export type NodeEdgeInfo = Schemas["NodeEdgeInfo"];

// Пометка «читает:/пишет:» в схеме логики, не нашедшая таблицу структуры (AL29).
export type UnresolvedDataRefAlert = Schemas["UnresolvedDataRefAlert"];
// То же для событий: «публикует:/потребляет:» без канала у брокеров (AL30).
export type UnresolvedChannelRefAlert = Schemas["UnresolvedChannelRefAlert"];
// И для конфигурации: «зависит от:» без параметра у ближайшего контейнера (AL33).
export type UnresolvedConfigRefAlert = Schemas["UnresolvedConfigRefAlert"];
export type SchemaAlerts = Schemas["AlertsResponse"];
// Напоминание «Документацию пора обновить»: CI сообщил о слиянии в репозиторий (AL37).
export type CodeChangeAlert = Schemas["CodeChangeAlert"];

export type Token = Schemas["Token"];
// Текущий пользователь (GET /auth/me): роль и признак администратора — из БД,
// а не из токена (токен несёт роль на момент входа).
export type Me = Schemas["MeResponse"];
// Публичные настройки входа (GET /auth/config, без авторизации) и демо-стенд
// (docs/tasks/demo-mode.md): пределы проекта и файла, превышение в превью импорта.
export type AuthConfig = Schemas["AuthConfig"];
export type DemoLimits = Schemas["DemoLimits"];
export type DemoExcess = Schemas["DemoExcess"];
// Личные токены доступа для ИИ-агентов (/tokens, docs/plan-remote-mcp.md): строка списка
// без секрета, выпуск и ответ на выпуск — секрет в нём показывается один раз.
export type PersonalToken = Schemas["PersonalTokenOut"];
export type PersonalTokenCreate = Schemas["PersonalTokenCreate"];
export type PersonalTokenCreated = Schemas["PersonalTokenCreated"];
// Админка пользователей (/admin/users): строка списка, создание, частичная правка.
export type AdminUser = Schemas["AdminUser"];
export type AdminUserCreate = Schemas["AdminUserCreate"];
export type AdminUserUpdate = Schemas["AdminUserUpdate"];

// Снимок удаляемого поддерева (узлы + рёбра + ghost-метаданные) для отката удаления
// через Undo: берётся ПЕРЕД delete, восстанавливается через POST /nodes/restore.
// openapi-typescript разводит Input/Output (у полей снимка есть дефолты) — берём
// Output (то, что отдаёт GET, со всеми полями); он присваиваем во входной body restore.
export type DeletionSnapshot = Schemas["DeletionSnapshot"];

// Экспорт схемы (или поддерева) в текст для скармливания LLM.
export type ExportResponse = Schemas["ExportResponse"];

// Роль — Literal контракта; администратор — отдельный признак is_admin, не роль.
export type UserRole = Me["role"];

// ── Бизнес-процессы (sequence-конструктор) ────────────────────────────────────
export type ProcessListItem = Schemas["ProcessListItem"];
export type ProcessDetail = Schemas["ProcessDetail"];
export type ProcessCreate = Schemas["ProcessCreate"];
export type ProcessUpdate = Schemas["ProcessUpdate"];
export type ProcessParticipant = Schemas["ParticipantOut"];
export type ProcessMessage = Schemas["MessageOut"];
// Чем сломан шаг (пометка на диаграмме и в панели шага).
export type MessageInvalidReason = NonNullable<ProcessMessage["invalid_reason"]>;
// Связь схемы, на которую можно поставить шаг (выбор из нескольких подходящих).
export type StepEdge = Schemas["StepEdgeOut"];
export type ProcessFragment = Schemas["FragmentOut"];
export type Channel = Schemas["ChannelOut"];
// Каталог схем для привязки шага: строки + владелец для подстановки. Считает бэк —
// правило владельца и скоуп поддеревьев там же, где проекция концов связи.
export type MessageDocCatalog = Schemas["MessageDocCatalog"];
export type DocChoice = Schemas["DocChoiceOut"];
export type ParticipantCreate = Schemas["ParticipantCreate"];
export type MessageCreate = Schemas["MessageCreate"];
export type MessageUpdate = Schemas["MessageUpdate"];
export type FragmentCreate = Schemas["FragmentCreate"];
export type FragmentUpdate = Schemas["FragmentUpdate"];
// Ветвь [иначе] у alt: со второй и дальше (первая начинается с from_order фрагмента).
export type BindResult = Schemas["BindResult"];
export type ReattachResult = Schemas["ReattachResult"];
// Импорт процесса из mermaid: превью → применение.
// Тело превью: текст, имя и необязательные уточнения сопоставления (overrides — для агента).
export type ProcessImportIn = Schemas["ProcessImportPreviewIn"];
export type ProcessImportApply = Schemas["ProcessImportApply"];
export type ProcessImportPreview = Schemas["ProcessImportPreview"];
export type ProcessImportResult = Schemas["ProcessImportResult"];
// Замена содержимого процесса диаграммой: итог импорта плюс номер версии перед заменой.
export type ProcessReplaceResult = Schemas["ProcessReplaceResult"];
export type BranchIn = Schemas["BranchIn"];
// Стиль стрелки сообщения (производный от плеча) — Literal из контракта.
export type MessageKind = Schemas["MessageOut"]["kind"];
export type FragmentKind = Schemas["FragmentOut"]["kind"];

// Структура БД (docs/plan-db-docs.md): «контракт» узла-базы — таблицы и колонки
// ЗАПИСЯМИ, а не текстом mermaid; ER-диаграмма из них производна. Обращения к данным
// (кто читает/пишет в рамках операции) записями НЕ хранятся: их истина — пометки
// «читает:/пишет:» в тексте схем логики вызывающих (пивот §9).
export type DbTable = Schemas["DbTableResponse"];
export type DbTableCreate = Schemas["DbTableCreate"];
export type DbTableUpdate = Schemas["DbTableUpdate"];
export type DbColumn = Schemas["DbColumnResponse"];
export type DbColumnCreate = Schemas["DbColumnCreate"];
export type DbColumnUpdate = Schemas["DbColumnUpdate"];
// Обратный индекс базы («кто ко мне ходит») — разворот тех же пометок на чтении.
export type TableUsage = Schemas["TableUsage"];
// Обратный индекс схемы логики («используется в процессах») — разворот привязок
// шагов (doc_id) на чтении, третья реализация приёма после таблиц и каналов.
export type NodeDocUsage = Schemas["NodeDocUsage"];

// Структура брокера (docs/plan-broker-docs.md): каналы и поля сообщений — тот же
// «контракт» узла, что таблицы у базы, но своей сущностью (у канала своя мета:
// доставка, ключ партиционирования, retention). Кто публикует и кто потребляет —
// пометки «публикует:/потребляет:» в текстах схем логики, записями не хранятся.
export type BrokerChannel = Schemas["BrokerChannelResponse"];
export type BrokerChannelCreate = Schemas["BrokerChannelCreate"];
export type BrokerChannelUpdate = Schemas["BrokerChannelUpdate"];
export type ChannelField = Schemas["ChannelFieldResponse"];
export type ChannelFieldCreate = Schemas["ChannelFieldCreate"];
export type ChannelFieldUpdate = Schemas["ChannelFieldUpdate"];
// Обратный индекс брокера («кто публикует / кто потребляет») — разворот пометок.
export type ChannelUsage = Schemas["ChannelUsage"];

// Конфигурация сервиса (docs/plan-config-docs.md): переменные окружения и параметры,
// от которых зависят развилки схем логики. Владелец — САМ сервис, а не отдельный узел,
// поэтому семья плоская: второго уровня, как колонки у таблиц, здесь нет. ЗНАЧЕНИЙ НЕТ:
// default_value — текст дефолта из кода, не значение среды.
export type ConfigParam = Schemas["ConfigParamResponse"];
export type ConfigParamCreate = Schemas["ConfigParamCreate"];
export type ConfigParamUpdate = Schemas["ConfigParamUpdate"];
// Обратный индекс конфигурации («какие схемы зависят от ручки») — разворот пометок.
// Узла в строке нет: сослаться может только схема того же объекта.
export type ConfigParamUsage = Schemas["ConfigParamUsage"];
// Живая плашка редактора дока: что означает каждая пометка присланного ТЕКСТА
// (POST /data-refs/preview) — статус резолва и готовая подпись цели.
export type DataRefPreviewItem = Schemas["DataRefPreviewItem"];
// Дозаливка структуры БД от агента: отчёт превью/применения.
export type DataImportReport = Schemas["DataImportReport"];
// Дозаливка каналов брокера от агента: свой отчёт — у канала своя мета и свои поля.
export type ChannelsImportReport = Schemas["ChannelsImportReport"];
// Дозаливка конфигурации сервиса: свой отчёт — параметры плоские, полей у них нет.
export type ConfigImportReport = Schemas["ConfigImportReport"];
// Разведка точек входа: отчёт превью/применения перечня и его строка. Действия свои
// (create/unchanged/described/vanished) — у разведки нет ни перезаписи, ни удалений.
export type ReconImportReport = Schemas["ReconImportReport"];
export type ReconItem = Schemas["ReconItem"];
export type ReconAction = ReconItem["action"];

// Версии документации объекта (docs/tasks/doc-versions.md): строка списка, список с
// pending, дельта версии (плоский список элементов) и один элемент с тремя
// представлениями «Изменения · Было · Стало». Представление — ровно одна форма: текст,
// построчная дельта или таблица; все четыре поля null — элемента на этой стороне нет.
export type VersionList = Schemas["VersionList"];
export type VersionOut = Schemas["VersionOut"];
export type VersionDiff = Schemas["VersionDiff"];
export type VersionItem = Schemas["VersionItem"];
export type VersionItemDetail = Schemas["VersionItemDetail"];
export type VersionView = Schemas["VersionView"];
// Откат к версии: что он сделает (окно подтверждения) и что сделал (номера версий,
// число удалённых объектов, замечания о том, что вернуть не удалось).
export type RestorePreview = Schemas["RestorePreview"];
export type RestoreOut = Schemas["RestoreOut"];
export type VersionCategory = VersionItem["category"];
export type VersionItemStatus = VersionItem["status"];
// Метка строки дельты: «» контекст, add/del, mod (заголовок куска или «было → стало»),
// move (только переставлена).
export type DiffMark = Schemas["DiffLine"]["mark"];
