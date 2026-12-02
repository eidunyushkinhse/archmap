// Панель «Рекомендации» (алерты схемы, спека alerts.md AL10–AL15): кнопка-лампочка
// с точкой вместо числа, панель «чистым списком» и разделы классов алертов.
//
// Процессные разделы отличаются от остальных классов: чинить повисшее сообщение
// на холсте нечего: связи у шага нет, а само сообщение живёт в процессе. Поэтому
// строка кликабельна ТОЛЬКО там, где переход в процесс передан (onOpenProcess),
// и молчит там, где его нет.
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, it, expect, vi } from "vitest";
import SchemaAlerts from "../SchemaAlerts";
import type { SchemaAlerts as Alerts } from "../../types";

const EMPTY: Alerts = {
  disconnected_nodes: [],
  intermediate_edges: [],
  isolated_groups: [],
  container_own_docs: [],
  persons_inside: [],
  dangling_messages: [],
  unbound_participants: [], orphan_legs: [],
  unresolved_data_refs: [],
  unresolved_channel_refs: [],
  unresolved_config_refs: [],
  broker_edge_channels: [],
  descendant_edges: [],
  unlinked_messages: [],
  undescribed_docs: [],
  component_facts: [],
  code_changes: [],
};

const DANGLING = {
  process_id: "proc-1",
  process_name: "Оформление заказа",
  message_id: "msg-1",
  caption: "создать заказ",
  from_name: "Покупатель",
  to_name: "Сервис заказов",
};

async function openPanel() {
  await userEvent.click(screen.getByRole("button", { name: "Рекомендации" }));
}

// Точка на кнопке — единственный след общего числа: класс, попавший в сумму,
// её зажигает. Числа на кнопке нет.
function dot(): Element | null {
  return document.querySelector(".ds-icon-btn .sa-dot");
}

// Первая строка пункта целиком (имя и то, что за ним).
function line(name: string): string | null | undefined {
  return screen.getByText(name).closest(".sa-line")?.textContent;
}

// ── Кнопка и панель (подача «А1. Чистый список», 2026-09-29) ─────────────────
// Рекомендации смотрят по желанию, а не под давлением: кнопка видна всегда,
// число заменено точкой, панель без иконок и цвета, у пустой схемы — пустое
// состояние вместо исчезающей кнопки и тоста.
const DISCONNECTED = { node_id: "n-7", node_name: "Уведомления" };

describe("SchemaAlerts: кнопка «Рекомендации»", () => {
  it("при нуле рекомендаций кнопка есть, точки нет", () => {
    render(<SchemaAlerts alerts={EMPTY} />);

    const btn = screen.getByRole("button", { name: "Рекомендации" });
    expect(btn.getAttribute("title")).toBe("Рекомендации");
    expect(dot()).toBeNull();
  });

  it("при total > 0 горит точка, числа на кнопке нет", () => {
    render(<SchemaAlerts alerts={{ ...EMPTY, disconnected_nodes: [DISCONNECTED, { ...DISCONNECTED, node_id: "n-8" }] }} />);

    expect(dot()).not.toBeNull();
    // Имя кнопки не несёт числа, в её тексте цифр нет: точка — не счётчик долга.
    const btn = screen.getByRole("button", { name: "Рекомендации" });
    expect(btn.textContent ?? "").not.toMatch(/\d/);
  });

  it("рост и обнуление: ни числа, ни пульса, ни тоста — только точка гаснет", () => {
    const { rerender } = render(<SchemaAlerts alerts={{ ...EMPTY, disconnected_nodes: [DISCONNECTED] }} />);
    rerender(
      <SchemaAlerts alerts={{ ...EMPTY, disconnected_nodes: [DISCONNECTED, { ...DISCONNECTED, node_id: "n-8" }] }} />,
    );
    expect(document.querySelector(".sa-ring")).toBeNull();

    rerender(<SchemaAlerts alerts={EMPTY} />);

    // Кнопка на месте, точка погасла, «Схема завершена» больше не всплывает.
    expect(screen.getByRole("button", { name: "Рекомендации" })).toBeTruthy();
    expect(dot()).toBeNull();
    expect(screen.queryByText(/Схема завершена/)).toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
  });

  // Вид один в обеих шапках (редизайн, фазы 4б и 5): тихая кнопка-значок нового языка,
  // как её сосед «Действия со схемой»; ни рамки, ни размера от места.
  it("кнопка — тихая кнопка-значок без своего размера", () => {
    render(<SchemaAlerts alerts={EMPTY} />);
    const btn = screen.getByRole("button", { name: "Рекомендации" });
    expect(btn).toHaveClass("ds-icon-btn");
    expect(btn).not.toHaveClass("sa-btn");
    expect(btn.style.width).toBe("");
    expect(btn.style.height).toBe("");
  });
});

describe("SchemaAlerts: панель «Рекомендации»", () => {
  // Пустое состояние — одна тихая фраза нового языка (ds-empty, редизайн, фаза 10).
  it("пустое состояние: «Рекомендаций нет»", async () => {
    render(<SchemaAlerts alerts={EMPTY} />);
    await openPanel();

    expect(screen.getByRole("dialog", { name: "Рекомендации" })).toBeTruthy();
    expect(screen.getByText("Рекомендаций нет")).toHaveClass("ds-empty");
    // Ни второй фразы, ни подзаголовка про «что ещё дополнить».
    expect(screen.queryByText(/Схема описана полностью/)).toBeNull();
    expect(screen.queryByText("Что ещё можно дополнить в схеме.")).toBeNull();
  });

  it("заголовок без подзаголовка, разделы подписью без числа; слова «алерт» нет", async () => {
    render(
      <SchemaAlerts
        alerts={{ ...EMPTY, disconnected_nodes: [DISCONNECTED, { ...DISCONNECTED, node_id: "n-8", node_name: "Поиск" }] }}
      />,
    );
    await openPanel();

    const panel = screen.getByRole("dialog", { name: "Рекомендации" });
    expect(screen.getByRole("heading", { name: "Рекомендации" })).toBeTruthy();
    expect(screen.queryByText("Что ещё можно дополнить в схеме.")).toBeNull();
    const head = screen.getByText("Объекты без связей").closest(".sa-sec-head");
    expect(head?.textContent).toBe("Объекты без связей");
    expect(screen.queryByText(/Рекомендаций нет/)).toBeNull();
    expect(panel.textContent ?? "").not.toMatch(/алерт|незавершённ/i);
  });

  // Панель — своя область нового языка: вид не зависит от шапки, где её открыли; якорь
  // и панель без инлайн-стилей (стили классами, schemaAlerts.css).
  it("панель — область нового языка, якорь и панель без инлайн-стилей", async () => {
    const { container } = render(<SchemaAlerts alerts={{ ...EMPTY, disconnected_nodes: [DISCONNECTED] }} />);
    await openPanel();

    const panel = screen.getByRole("dialog", { name: "Рекомендации" });
    expect(panel).toHaveClass("sa-panel", "ds");
    expect(container.firstElementChild).toHaveClass("sa-anchor");
    expect(container.querySelectorAll("[style]")).toHaveLength(0);
  });

  it("пункт — текст с подсказкой «Показать на схеме», без стрелки; без перехода подсказки нет", async () => {
    const { unmount } = render(
      <SchemaAlerts alerts={{ ...EMPTY, disconnected_nodes: [DISCONNECTED] }} onLocate={vi.fn()} />,
    );
    await openPanel();
    const row = screen.getByText("Уведомления").closest(".sa-item");
    expect(row?.getAttribute("role")).toBe("button");
    expect(row?.getAttribute("title")).toBe("Показать на схеме");
    // Стрелки перехода у строки нет: переход обещают подложка под курсором и подсказка.
    expect(row?.textContent).toBe("Уведомления");
    expect(screen.getByRole("button", { name: "Уведомления" })).toBeTruthy();
    unmount();

    render(<SchemaAlerts alerts={{ ...EMPTY, disconnected_nodes: [DISCONNECTED] }} />);
    await openPanel();
    const still = screen.getByText("Уведомления").closest(".sa-item");
    expect(still?.getAttribute("title")).toBeNull();
    expect(still?.getAttribute("role")).toBeNull();
  });

  it("клавиатура: Enter и пробел ведут к цели и закрывают панель", async () => {
    const onLocate = vi.fn();
    render(<SchemaAlerts alerts={{ ...EMPTY, disconnected_nodes: [DISCONNECTED] }} onLocate={onLocate} />);
    await openPanel();

    fireEvent.keyDown(screen.getByRole("button", { name: "Уведомления" }), { key: "Enter" });
    expect(onLocate).toHaveBeenCalledWith({ kind: "node", id: "n-7" });
    expect(screen.queryByRole("dialog")).toBeNull();

    await openPanel();
    fireEvent.keyDown(screen.getByRole("button", { name: "Уведомления" }), { key: " " });
    expect(onLocate).toHaveBeenCalledTimes(2);
  });

  it("закрывается повторным кликом, кликом вне и Escape", async () => {
    render(<SchemaAlerts alerts={EMPTY} />);

    await openPanel();
    await openPanel();
    expect(screen.queryByRole("dialog")).toBeNull();

    await openPanel();
    fireEvent.mouseDown(document.body);
    expect(screen.queryByRole("dialog")).toBeNull();

    await openPanel();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

// ── Документацию пора обновить (AL37) ───────────────────────────────────────
// Сигнал CI о слияниях в репозиторий: строка — имя репозитория и тихо число слияний.
// Сколько объектов ждут обновления, говорит плашка сигнала, а не строка панели.
describe("SchemaAlerts: документацию пора обновить (AL37)", () => {
  const CODE_CHANGE = {
    id: "cc1", repo: "github.com/yarmarka/orders", merges: 3,
    first_at: "2026-11-20T10:00:00Z", last_at: "2026-11-22T10:00:00Z",
    first_commit: null, last_commit: null, branch: "main",
    nodes: [{ node_id: "n1", node_name: "Order API" }, { node_id: "n2", node_name: "Оркестратор" }],
  };

  it("строка: имя репозитория основным цветом и тихо число слияний, без числа объектов", async () => {
    render(<SchemaAlerts alerts={{ ...EMPTY, code_changes: [CODE_CHANGE] }} onLocate={vi.fn()} />);
    expect(dot()).not.toBeNull();
    await openPanel();

    const row = screen.getByRole("button", { name: /github\.com\/yarmarka\/orders/ });
    expect(row.textContent).toBe("github.com/yarmarka/orders 3 слияния");
    // Имя без своего класса: ни полужирного, ни тихого цвета.
    expect(screen.getByText("github.com/yarmarka/orders").className).toBe("");
    expect(screen.getByText("3 слияния")).toHaveClass("sa-muted");
  });

  it("слово по числу слияний", async () => {
    const { unmount } = render(<SchemaAlerts alerts={{ ...EMPTY, code_changes: [{ ...CODE_CHANGE, merges: 1 }] }} />);
    await openPanel();
    expect(screen.getByText("1 слияние")).toBeTruthy();
    unmount();

    render(<SchemaAlerts alerts={{ ...EMPTY, code_changes: [{ ...CODE_CHANGE, merges: 5 }] }} />);
    await openPanel();
    expect(screen.getByText("5 слияний")).toBeTruthy();
  });
});

describe("SchemaAlerts: шаги без схемы логики (AL34)", () => {
  // Алерт ПОЛНОТЫ (решение Р4): любой шаг с doc_id = NULL, включая самосообщения.
  // Не «сломалось», а «не документировано» — гаснет привязкой шагов к схемам.
  const UNLINKED = {
    process_id: "proc-1",
    process_name: "Оформление заказа",
    message_id: "msg-2",
    caption: "номер заказа",
    from_name: "Сервис заказов",
    to_name: "Покупатель",
  };

  it("зажигает точку и ведёт в процесс", async () => {
    const onOpenProcess = vi.fn();
    render(
      <SchemaAlerts alerts={{ ...EMPTY, unlinked_messages: [UNLINKED] }} onOpenProcess={onOpenProcess} />,
    );

    expect(dot()).not.toBeNull();
    await openPanel();
    expect(screen.getByText("Шаги без схемы логики")).toBeTruthy();
    expect(screen.getByText("Сервис заказов → Покупатель")).toBeTruthy();
    // Пункт процесса подсказывает свой переход, а не «Показать на схеме».
    expect(screen.getByText(/Оформление заказа/).closest(".sa-item")?.getAttribute("title")).toBe("Открыть процесс");

    await userEvent.click(screen.getByText(/Оформление заказа/));

    expect(onOpenProcess).toHaveBeenCalledWith("proc-1");
  });
});

describe("SchemaAlerts: объекты с неописанными схемами логики (AL35)", () => {
  // Одна строка на объект, а не на заглушку: после разведки монолита заглушек две
  // сотни, и панель из двухсот строк — стена. Построчный бэклог — на странице объекта.
  const UNDESCRIBED = { node_id: "n-1", node_name: "Сервис заказов", count: 13 };

  it("объект с заглушками — одна строка, строка ведёт к объекту", async () => {
    const onLocate = vi.fn();
    render(<SchemaAlerts alerts={{ ...EMPTY, undescribed_docs: [UNDESCRIBED] }} onLocate={onLocate} />);

    expect(dot()).not.toBeNull();
    await openPanel();
    expect(screen.getByText("Объекты с неописанными схемами логики")).toBeTruthy();
    expect(screen.getByText("13 схем")).toBeTruthy();

    await userEvent.click(screen.getByText("Сервис заказов"));

    expect(onLocate).toHaveBeenCalledWith({ kind: "node", id: "n-1" });
  });
});

describe("SchemaAlerts: сообщения без связи", () => {
  it("зажигает точку на кнопке", async () => {
    render(<SchemaAlerts alerts={{ ...EMPTY, dangling_messages: [DANGLING] }} />);

    // Точка горит только при ненулевом total — значит новый класс в сумму входит.
    expect(dot()).not.toBeNull();
    await openPanel();
    expect(screen.getByText("Незадокументированные сообщения")).toBeTruthy();
    expect(screen.getByText(/Оформление заказа/)).toBeTruthy();
    expect(screen.getByText("Покупатель → Сервис заказов")).toBeTruthy();
  });

  it("без обработчика перехода строка НЕ кликабельна", async () => {
    // Редактор-карта: onOpenProcess не передан — строка не должна прикидываться
    // кнопкой, ведущей в никуда.
    render(<SchemaAlerts alerts={{ ...EMPTY, dangling_messages: [DANGLING] }} onLocate={vi.fn()} />);
    await openPanel();

    const row = screen.getByText(/Оформление заказа/).closest(".sa-item");
    expect(row?.getAttribute("role")).toBeNull();
  });

  it("с обработчиком ведёт в процесс по его id", async () => {
    const onOpenProcess = vi.fn();
    render(<SchemaAlerts alerts={{ ...EMPTY, dangling_messages: [DANGLING] }} onOpenProcess={onOpenProcess} />);
    await openPanel();

    await userEvent.click(screen.getByText(/Оформление заказа/));

    expect(onOpenProcess).toHaveBeenCalledWith("proc-1");
  });

  it("сообщение без подписи показывается явно, а не пустой строкой", async () => {
    render(<SchemaAlerts alerts={{ ...EMPTY, dangling_messages: [{ ...DANGLING, caption: null }] }} />);
    await openPanel();

    expect(screen.getByText(/без подписи/)).toBeTruthy();
  });
});

// ── Незадокументированные участники (AL27) ───────────────────────────────────
// Симметрия повисшему сообщению: линия жизни на диаграмме есть, объекта архитектуры
// за ней нет. Чинится привязкой на шапке участника — поэтому строка ведёт В ПРОЦЕСС,
// а не на холст: на холсте этого участника попросту нет.
const UNBOUND = {
  process_id: "p1",
  process_name: "Оформление заказа",
  participant_id: "u1",
  name: "Биллинг",
};

describe("SchemaAlerts: участники без узла схемы", () => {
  it("зажигает точку на кнопке", async () => {
    render(<SchemaAlerts alerts={{ ...EMPTY, unbound_participants: [UNBOUND] }} />);

    expect(dot()).not.toBeNull();
    await openPanel();
    expect(screen.getByText("Незадокументированные участники")).toBeTruthy();
    expect(screen.getByText("Биллинг")).toBeTruthy();
  });

  it("ведёт в процесс, а не на холст", async () => {
    const onOpenProcess = vi.fn();
    render(
      <SchemaAlerts
        alerts={{ ...EMPTY, unbound_participants: [UNBOUND] }}
        onLocate={vi.fn()}
        onOpenProcess={onOpenProcess}
      />,
    );
    await openPanel();

    await userEvent.click(screen.getByText("Биллинг"));

    expect(onOpenProcess).toHaveBeenCalledWith("p1");
  });

  it("без обработчика перехода строка НЕ кликабельна", async () => {
    render(<SchemaAlerts alerts={{ ...EMPTY, unbound_participants: [UNBOUND] }} onLocate={vi.fn()} />);
    await openPanel();

    expect(screen.getByText("Биллинг").closest(".sa-item")?.getAttribute("role")).toBeNull();
  });
});

// ── Ответ на асинхронном канале (AL28) ───────────────────────────────────────
// Связь на месте, а плеча «ответ» у неё больше нет: канал сменили на асинхронный
// уже после того, как шаг создан. Отдельный класс от «сообщений без связи» —
// «Восстановить связи» такой шаг не чинит.
const ORPHAN_LEG = {
  process_id: "proc-9",
  process_name: "Оформление заказа",
  message_id: "msg-9",
  caption: "номер заказа",
  edge_label: "оформить заказ",
  from_name: "Сервис заказов",
  to_name: "Покупатель",
};

describe("SchemaAlerts: ответ на асинхронном канале", () => {
  it("строка называет процесс, шаг и канал", async () => {
    render(<SchemaAlerts alerts={{ ...EMPTY, orphan_legs: [ORPHAN_LEG] }} />);
    await openPanel();

    expect(screen.getByText(/«номер заказа»/)).toBeTruthy();
    // Канал — через запятую за концами, без склейки точкой.
    expect(screen.getByText("Сервис заказов → Покупатель, канал «оформить заказ»")).toBeTruthy();
  });

  it("входит в общее число: зажигает точку на кнопке", async () => {
    render(<SchemaAlerts alerts={{ ...EMPTY, orphan_legs: [ORPHAN_LEG] }} />);

    expect(dot()).not.toBeNull();
  });

  it("строка ведёт В ПРОЦЕСС — чинить на холсте нечего", async () => {
    const onOpenProcess = vi.fn();
    render(<SchemaAlerts alerts={{ ...EMPTY, orphan_legs: [ORPHAN_LEG] }} onOpenProcess={onOpenProcess} />);
    await openPanel();

    await userEvent.click(screen.getByText(/«номер заказа»/));

    expect(onOpenProcess).toHaveBeenCalledWith("proc-9");
  });
});

// ── Обращения к неописанным данным (AL29) ────────────────────────────────────
// Пометка «читает:/пишет:» в схеме логики — обещание факта. Невыполненное обещание
// молчать не должно: обратный индекс базы такую пометку не показывает вовсе, а
// битую КОЛОНКУ показывает как обращение к таблице целиком — панель остаётся
// единственным местом, где расхождение текста со структурой видно.
const BROKEN_REF = {
  node_id: "n1",
  node_name: "Биллинг",
  doc_id: "d1",
  doc_name: "POST /pay",
  ref: "ordrs.status",
  mode: "write" as const,
  reason: "unknown_table" as const,
};

describe("SchemaAlerts: обращения к неописанным данным", () => {
  it("строка называет объект, док, пометку и причину", async () => {
    render(<SchemaAlerts alerts={{ ...EMPTY, unresolved_data_refs: [BROKEN_REF] }} />);

    // Точка горит только при ненулевом total — значит класс входит в общее число.
    expect(dot()).not.toBeNull();
    await openPanel();

    expect(screen.getByText("Обращения к неописанным данным")).toBeTruthy();
    // Где: объект, косая черта, имя схемы и двоеточие.
    expect(screen.getByText("Биллинг / POST /pay:")).toHaveClass("sa-where");
    expect(screen.getByText("«ordrs.status»")).toBeTruthy();
    // Причина — не украшение: без неё непонятно, что чинить.
    expect(screen.getByText(/таблица не найдена/)).toBeTruthy();
  });

  it("причина зависит от reason", async () => {
    const { unmount } = render(
      <SchemaAlerts alerts={{ ...EMPTY, unresolved_data_refs: [{ ...BROKEN_REF, reason: "ambiguous" }] }} />,
    );
    await openPanel();
    // Неоднозначность лечится квалификатором — текст обязан его назвать.
    expect(screen.getByText(/таблица с таким именем есть в нескольких базах, укажите «база \/ таблица»/)).toBeTruthy();
    unmount();

    render(
      <SchemaAlerts alerts={{ ...EMPTY, unresolved_data_refs: [{ ...BROKEN_REF, reason: "unknown_column" }] }} />,
    );
    await openPanel();
    expect(screen.getByText(/колонки нет в таблице/)).toBeTruthy();
  });

  it("ведёт к узлу-владельцу дока: чинится текст пометки, а не структура базы", async () => {
    const onLocate = vi.fn();
    render(<SchemaAlerts alerts={{ ...EMPTY, unresolved_data_refs: [BROKEN_REF] }} onLocate={onLocate} />);
    await openPanel();

    await userEvent.click(screen.getByText("«ordrs.status»"));

    expect(onLocate).toHaveBeenCalledWith({ kind: "node", id: "n1" });
  });

  it("пустая группа не рендерится", async () => {
    // Как и остальные категории: пустая секция в панели не появляется.
    render(<SchemaAlerts alerts={{ ...EMPTY, dangling_messages: [DANGLING] }} />);
    await openPanel();

    expect(screen.queryByText("Обращения к неописанным данным")).toBeNull();
  });
});

const BROKEN_CHANNEL = {
  node_id: "n1",
  node_name: "Заказы",
  doc_id: "d1",
  doc_name: "POST /orders",
  ref: "создание",
  mode: "publish" as const,
  reason: "unknown_channel" as const,
};

describe("SchemaAlerts: обращения к неописанным каналам", () => {
  it("строка называет объект, док, пометку и причину", async () => {
    render(<SchemaAlerts alerts={{ ...EMPTY, unresolved_channel_refs: [BROKEN_CHANNEL] }} />);

    // Точка горит только при ненулевом total — значит класс входит в общее число.
    expect(dot()).not.toBeNull();
    await openPanel();

    expect(screen.getByText("Обращения к неописанным каналам")).toBeTruthy();
    expect(screen.getByText("Заказы / POST /orders:")).toHaveClass("sa-where");
    expect(screen.getByText("«создание»")).toBeTruthy();
    expect(screen.getByText(/канал не найден у брокеров проекта/)).toBeTruthy();
  });

  it("причина зависит от reason, и неоднозначность зовёт квалификатор БРОКЕРА", async () => {
    const { unmount } = render(
      <SchemaAlerts alerts={{ ...EMPTY, unresolved_channel_refs: [{ ...BROKEN_CHANNEL, reason: "ambiguous" }] }} />,
    );
    await openPanel();
    // «БД / таблица» здесь послало бы чинить не туда — слова свои.
    expect(screen.getByText(/канал с таким именем есть у нескольких брокеров, укажите «брокер \/ канал»/)).toBeTruthy();
    unmount();

    render(
      <SchemaAlerts alerts={{ ...EMPTY, unresolved_channel_refs: [{ ...BROKEN_CHANNEL, reason: "unknown_field" }] }} />,
    );
    await openPanel();
    expect(screen.getByText(/поля нет в канале/)).toBeTruthy();
  });

  it("класс отдельный от данных: секции не смешиваются", async () => {
    render(
      <SchemaAlerts
        alerts={{ ...EMPTY, unresolved_data_refs: [BROKEN_REF], unresolved_channel_refs: [BROKEN_CHANNEL] }}
      />,
    );
    // Оба класса входят в общее число рекомендаций.
    expect(dot()).not.toBeNull();
    await openPanel();

    expect(screen.getByText("Обращения к неописанным данным")).toBeTruthy();
    expect(screen.getByText("Обращения к неописанным каналам")).toBeTruthy();
    expect(screen.getByText("«ordrs.status»")).toBeTruthy();
    expect(screen.getByText("«создание»")).toBeTruthy();
  });

  it("ведёт к узлу-владельцу дока: чинится текст пометки, а не структура брокера", async () => {
    const onLocate = vi.fn();
    render(
      <SchemaAlerts alerts={{ ...EMPTY, unresolved_channel_refs: [BROKEN_CHANNEL] }} onLocate={onLocate} />,
    );
    await openPanel();

    await userEvent.click(screen.getByText("«создание»"));

    expect(onLocate).toHaveBeenCalledWith({ kind: "node", id: "n1" });
  });

  it("пустая группа не рендерится", async () => {
    render(<SchemaAlerts alerts={{ ...EMPTY, unresolved_data_refs: [BROKEN_REF] }} />);
    await openPanel();

    expect(screen.queryByText("Обращения к неописанным каналам")).toBeNull();
  });
});

// ── Связи с брокером без канала (AL31) ───────────────────────────────────────
// Стрелка «сервис → брокер» обязана назвать топик (решение пользователя №4). Канал —
// ссылка по ИМЕНИ, не FK, поэтому шов «стрелка ↔ структура брокера» виден только здесь.
// Чинится в инспекторе самой связи, поэтому строка ведёт К СВЯЗИ, а не к брокеру.

const BROKER_EDGE = {
  edge_id: "e1",
  source_name: "orders",
  target_name: "Kafka",
  broker_name: "Kafka",
  channel: null as string | null,
  reason: "missing" as const,
};

describe("SchemaAlerts: связи с брокером без канала", () => {
  it("связь без канала названа концами и зажигает точку", async () => {
    render(<SchemaAlerts alerts={{ ...EMPTY, broker_edge_channels: [BROKER_EDGE] }} />);

    expect(dot()).not.toBeNull();
    await openPanel();

    expect(screen.getByText("Связи с брокером без канала")).toBeTruthy();
    expect(screen.getByText(/orders → Kafka/)).toBeTruthy();
    expect(screen.getByText(/канал не указан/)).toBeTruthy();
  });

  it("неизвестный канал показан вместе с брокером, у которого его искали", async () => {
    render(
      <SchemaAlerts
        alerts={{
          ...EMPTY,
          broker_edge_channels: [{ ...BROKER_EDGE, channel: "orders.creted", reason: "unknown" }],
        }}
      />,
    );
    await openPanel();

    // Причины разные по смыслу починки: дописать канал ≠ исправить опечатку/описать канал.
    expect(screen.getByText("«orders.creted»")).toBeTruthy();
    expect(screen.getByText(/не найден у брокера «Kafka»/)).toBeTruthy();
    expect(screen.queryByText(/канал не указан/)).toBeNull();
  });

  it("ведёт к СВЯЗИ на схеме: канал правится в её инспекторе", async () => {
    const onLocate = vi.fn();
    render(
      <SchemaAlerts alerts={{ ...EMPTY, broker_edge_channels: [BROKER_EDGE] }} onLocate={onLocate} />,
    );
    await openPanel();

    await userEvent.click(screen.getByText(/orders → Kafka/));

    expect(onLocate).toHaveBeenCalledWith({ kind: "edge", id: "e1" });
  });

  it("пустая группа не рендерится", async () => {
    render(<SchemaAlerts alerts={{ ...EMPTY, unresolved_data_refs: [BROKEN_REF] }} />);
    await openPanel();

    expect(screen.queryByText("Связи с брокером без канала")).toBeNull();
  });
});

// ── Связи с собственной частью (AL32) ────────────────────────────────────────
// Совет здесь ПРОТИВОПОЛОЖЕН соседней секции «Связи в систему или контейнер»: не
// «уточните конец» (конец уже часть этого же объекта), а «удалите или
// перевесьте». Паритет с превью импорта (К4): два взаимоисключающих совета на одну
// связь — то, ради чего класс и заведён.

const SELF_NEST = {
  edge_id: "e9",
  label: null as string | null,
  source_id: "n1",
  source_name: "background-workers",
  target_id: "n2",
  target_name: "email-senders",
  source_is_part: false,
};

describe("SchemaAlerts: связи с собственной частью", () => {
  it("названа концами, объясняет вложенность и зажигает точку", async () => {
    render(<SchemaAlerts alerts={{ ...EMPTY, descendant_edges: [SELF_NEST] }} />);

    expect(dot()).not.toBeNull();
    await openPanel();

    expect(screen.getByText("Связи с собственной частью")).toBeTruthy();
    expect(screen.getByText(/background-workers → email-senders/)).toBeTruthy();
    // Часть подсвечена как конец-нарушитель, целое названо рядом.
    expect(screen.getByText("«email-senders»")).toBeTruthy();
    expect(screen.getByText(/входит в «background-workers»/)).toBeTruthy();
    expect(screen.getByText(/связь лишняя, поэтому её можно удалить или перенести на другой объект/)).toBeTruthy();
  });

  it("обратное направление называет частью источник", async () => {
    render(
      <SchemaAlerts
        alerts={{
          ...EMPTY,
          descendant_edges: [{
            ...SELF_NEST,
            source_name: "email-senders",
            target_name: "background-workers",
            source_is_part: true,
          }],
        }}
      />,
    );
    await openPanel();

    expect(screen.getByText("«email-senders»")).toBeTruthy();
    expect(screen.getByText(/входит в «background-workers»/)).toBeTruthy();
  });

  it("ведёт к СВЯЗИ на схеме: чинится сама связь", async () => {
    const onLocate = vi.fn();
    render(
      <SchemaAlerts alerts={{ ...EMPTY, descendant_edges: [SELF_NEST] }} onLocate={onLocate} />,
    );
    await openPanel();

    await userEvent.click(screen.getByText(/background-workers → email-senders/));

    expect(onLocate).toHaveBeenCalledWith({ kind: "edge", id: "e9" });
  });

  it("пустая группа не рендерится", async () => {
    render(<SchemaAlerts alerts={{ ...EMPTY, unresolved_data_refs: [BROKEN_REF] }} />);
    await openPanel();

    expect(screen.queryByText("Связи с собственной частью")).toBeNull();
  });
});

const BROKEN_PARAM = {
  node_id: "n1",
  node_name: "Заказы",
  doc_id: "d1",
  doc_name: "POST /orders",
  ref: "FEATURE_Y",
  container_id: "n1",
  container_name: "Заказы",
};

describe("SchemaAlerts: обращения к неописанным параметрам", () => {
  it("строка называет объект, док, пометку и оба выхода починки", async () => {
    render(<SchemaAlerts alerts={{ ...EMPTY, unresolved_config_refs: [BROKEN_PARAM] }} />);

    expect(dot()).not.toBeNull();
    await openPanel();

    expect(screen.getByText("Обращения к неописанным параметрам")).toBeTruthy();
    expect(screen.getByText("Заказы / POST /orders:")).toHaveClass("sa-where");
    expect(screen.getByText("«FEATURE_Y»")).toBeTruthy();
    // Класс ловит и прозу («зависит от: нагрузки») — подсказка обязана называть
    // второй выход, иначе такая строка читается как шум продукта.
    expect(screen.getByText(/параметра нет в конфигурации объекта/)).toBeTruthy();
    expect(screen.getByText(/уберите двоеточие после «зависит от»/)).toBeTruthy();
  });

  it("схема компонента называет контейнер, где искали параметр", async () => {
    const component = { ...BROKEN_PARAM, node_id: "n2", node_name: "api", container_name: "orders" };
    render(<SchemaAlerts alerts={{ ...EMPTY, unresolved_config_refs: [component] }} />);
    await openPanel();

    expect(
      screen.getByText(
        /параметра нет в конфигурации контейнера «orders»\. Опишите его там, а если это обычная фраза, уберите двоеточие/,
      ),
    ).toBeTruthy();
    expect(screen.queryByText(/конфигурации объекта/)).toBeNull();
  });

  it("схема у системы зовёт перенести её контейнеру или компоненту", async () => {
    const system = { ...BROKEN_PARAM, container_id: null, container_name: null };
    render(<SchemaAlerts alerts={{ ...EMPTY, unresolved_config_refs: [system] }} />);
    await openPanel();

    expect(
      screen.getByText(
        /схема у системы, а параметры хранятся у контейнера\. Перенесите схему контейнеру или компоненту, а если это обычная фраза, уберите двоеточие/,
      ),
    ).toBeTruthy();
  });

  it("три семьи пометок живут отдельными секциями", async () => {
    render(
      <SchemaAlerts
        alerts={{
          ...EMPTY,
          unresolved_data_refs: [BROKEN_REF],
          unresolved_channel_refs: [BROKEN_CHANNEL],
          unresolved_config_refs: [BROKEN_PARAM],
        }}
      />,
    );
    expect(dot()).not.toBeNull();
    await openPanel();

    expect(screen.getByText("Обращения к неописанным данным")).toBeTruthy();
    expect(screen.getByText("Обращения к неописанным каналам")).toBeTruthy();
    expect(screen.getByText("Обращения к неописанным параметрам")).toBeTruthy();
  });

  it("ведёт к узлу-владельцу: он же владелец параметра", async () => {
    const onLocate = vi.fn();
    render(
      <SchemaAlerts alerts={{ ...EMPTY, unresolved_config_refs: [BROKEN_PARAM] }} onLocate={onLocate} />,
    );
    await openPanel();

    await userEvent.click(screen.getByText("«FEATURE_Y»"));

    expect(onLocate).toHaveBeenCalledWith({ kind: "node", id: "n1" });
  });
});

// ── Системы и контейнеры со своей документацией (AL24) и факты компонентов (AL36) ──
// Совет AL24 — по элементу архитектуры: у системы не на месте всё, у контейнера с
// компонентами — только схемы логики. Факты процесса у компонента — свой раздел сразу
// следом: что осталось и у какого контейнера им место.

const OWN_DOCS = {
  node_id: "s1", node_name: "Торговля", element_effective: "system" as const,
  has_docs: false, has_spec: true, has_config: false,
};
const COMPONENT_FACTS = {
  node_id: "a1", node_name: "orders/api", container_id: "o1", container_name: "orders",
  has_spec: true, has_config: true, has_sites: false,
};

describe("SchemaAlerts: документация не на своём месте", () => {
  it("система и контейнер — одно имя раздела, совет по элементу", async () => {
    render(
      <SchemaAlerts
        alerts={{
          ...EMPTY,
          container_own_docs: [
            OWN_DOCS,
            { ...OWN_DOCS, node_id: "o1", node_name: "orders", element_effective: "container", has_docs: true },
          ],
        }}
      />,
    );
    expect(dot()).not.toBeNull();
    await openPanel();

    const head = screen.getByText("Системы и контейнеры со своей документацией").closest(".sa-sec-head");
    expect(head?.textContent).toBe("Системы и контейнеры со своей документацией");
    expect(screen.getByText("Торговля").nextElementSibling?.textContent).toBe(
      "спецификацию, конфигурацию и схемы логики можно перенести контейнерам этой системы",
    );
    expect(screen.getByText("orders").nextElementSibling?.textContent).toBe(
      "схемы логики описывают код компонентов, поэтому перенесите их компонентам",
    );
  });

  it("факты компонента: что осталось и контейнер, раздел сразу после документации", async () => {
    render(
      <SchemaAlerts
        alerts={{
          ...EMPTY,
          container_own_docs: [OWN_DOCS],
          component_facts: [
            COMPONENT_FACTS,
            { ...COMPONENT_FACTS, node_id: "w1", node_name: "worker", has_config: false },
            { ...COMPONENT_FACTS, node_id: "h1", node_name: "handlers", has_spec: false, has_sites: true },
          ],
        }}
      />,
    );
    await openPanel();

    const titles = [...document.querySelectorAll(".sa-sec-head")].map((s) => s.textContent);
    expect(titles).toEqual(["Системы и контейнеры со своей документацией", "Конфигурация и спецификации у компонентов"]);
    // Имя компонента и за ним тихо то, что осталось, без точки между ними.
    expect(line("orders/api")).toBe("orders/api конфигурация, спецификация");
    expect(screen.getByText("конфигурация, спецификация")).toHaveClass("sa-muted");
    expect(line("worker")).toBe("worker спецификация");
    // порядок слов: конфигурация, спецификация, площадки
    expect(line("handlers")).toBe("handlers конфигурация, площадки");
    expect(screen.getAllByText("можно собрать у контейнера «orders»")).toHaveLength(3);
  });

  it("у компонента только площадки — их задают контейнеру, а не собирают", async () => {
    render(
      <SchemaAlerts
        alerts={{
          ...EMPTY,
          component_facts: [{ ...COMPONENT_FACTS, has_spec: false, has_config: false, has_sites: true }],
        }}
      />,
    );
    await openPanel();

    expect(line("orders/api")).toBe("orders/api площадки");
    expect(screen.getByText("orders/api").nextElementSibling?.textContent).toBe(
      "площадки можно задать контейнеру «orders»",
    );
    expect(screen.queryByText("можно собрать у контейнера «orders»")).toBeNull();
  });

  it("факты компонента зажигают точку и ведут к компоненту", async () => {
    const onLocate = vi.fn();
    render(<SchemaAlerts alerts={{ ...EMPTY, component_facts: [COMPONENT_FACTS] }} onLocate={onLocate} />);
    expect(dot()).not.toBeNull();
    await openPanel();

    await userEvent.click(screen.getByText("orders/api"));

    expect(onLocate).toHaveBeenCalledWith({ kind: "node", id: "a1" });
  });

  it("заголовки словами продукта: система, часть, без старого «контейнера» у пользователей", async () => {
    render(
      <SchemaAlerts
        alerts={{
          ...EMPTY,
          intermediate_edges: [{
            edge_id: "e1", label: null, source_id: "p", source_name: "Покупатель",
            target_id: "s1", target_name: "Торговля", source_is_intermediate: false, target_is_intermediate: true,
          }],
          persons_inside: [{ node_id: "p", node_name: "Покупатель", parent_id: "s1", parent_name: "Торговля" }],
          container_own_docs: [OWN_DOCS],
          component_facts: [COMPONENT_FACTS],
        }}
      />,
    );
    await openPanel();

    expect(screen.getByText("Связи в систему или контейнер")).toBeTruthy();
    expect(screen.getByText("Пользователи внутри системы")).toBeTruthy();
    const panel = screen.getByRole("dialog", { name: "Рекомендации" });
    // Внутреннее «спека» в продукт не попадает — только «спецификация».
    expect(panel.textContent ?? "").not.toMatch(/спек/i);
  });
});
