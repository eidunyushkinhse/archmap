// Панель шага: выбор связи из нескольких подходящих (репорт агента 2026-12-01).
//
// Сам шаг встаёт только на единственную подходящую связь. Когда их несколько (связи
// двух компонентов контейнера в брокер, рабочий канал и поток ошибок), шаг ждёт выбора,
// и выбрать его раньше было нечем. Тесты закрепляют:
//   • список подходящих связей приходит с бэка (правило подбора одно, channel_index);
//   • выбор пишет связь шага с версией (CAS) и кладёт откат в историю;
//   • при чтении строка «Связь» видна только там, где связь выбрана из нескольких: у
//     шага с единственной подходящей она шум.
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ProcessCanvas from "../processes/ProcessCanvas";
import { processesApi } from "../../api/processes";
import type { ProcessDetail } from "../../types";

vi.mock("../processes/SequenceDiagram", () => ({
  default: (props: { onMessageClick?: (id: string) => void }) => (
    <button onClick={() => props.onMessageClick?.("m1")}>click-m1</button>
  ),
}));
vi.mock("../MessageComposer", () => ({ default: () => null }));
vi.mock("../processes/ParticipantPicker", () => ({ default: () => null }));
const histPush = vi.fn<(entry: {
  label: string;
  undo: () => Promise<void> | void;
  redo: () => Promise<void> | void;
}) => void>();
vi.mock("../processes/useProcessHistory", () => ({
  useProcessHistory: () => ({
    push: histPush, undo: vi.fn(), redo: vi.fn(),
    canUndo: false, canRedo: false, undoLabel: null, redoLabel: null,
  }),
}));
vi.mock("../../api/processes", () => ({
  processesApi: {
    get: vi.fn(), directions: vi.fn(), updateMessage: vi.fn(), removeMessage: vi.fn(),
    addMessage: vi.fn(), removeParticipant: vi.fn(), reattach: vi.fn(),
    detachMessages: vi.fn(), messageDocs: vi.fn(), messageEdges: vi.fn(),
  },
}));
vi.mock("../../api/nodes", () => ({ nodesApi: { get: vi.fn() }, edgesApi: { update: vi.fn() } }));

// Шаг «A публикует в M» между контейнером и брокером: подходят связи двух компонентов.
const ЖДЁТ = {
  edge_id: null, leg: "forward", kind: "forward", technology: null, valid: false,
  invalid_reason: "not_chosen", edge_candidates: 2, edge_synchronous: null,
  edge_source_path: null, edge_target_path: null, edge_label: null,
  from_participant_id: "pa", to_participant_id: "pm",
  doc_id: null, doc_node_id: null, doc_name: null, version: 3,
};
const detail = (msg: object) => ({
  id: "p1", name: "Публикация", scope_node_id: null, scope_name: null,
  participants: [
    { id: "pa", node_id: "na", name: "A", role: null, shape: "service",
      is_external: false, status: "existing", order: 0 },
    { id: "pm", node_id: "nm", name: "M", role: null, shape: "broker",
      is_external: false, status: "existing", order: 1 },
  ],
  messages: [{ ...msg, id: "m1", order: 0, caption: "публикует" }],
  fragments: [],
}) as unknown as ProcessDetail;
const ВЫБРАНА = {
  ...ЖДЁТ, edge_id: "e2", kind: "async", technology: "Kafka", valid: true, invalid_reason: null,
  edge_synchronous: false, edge_source_path: "Ярмарка / A / A2", edge_target_path: "Ярмарка / M",
  edge_label: "пишет Y",
};
const СВЯЗИ = [
  { edge_id: "e1", source_path: "Ярмарка / A / A1", target_path: "Ярмарка / M",
    label: "пишет X", technology: "Kafka", synchronous: false },
  { edge_id: "e2", source_path: "Ярмарка / A / A2", target_path: "Ярмарка / M",
    label: "пишет Y", technology: "Kafka", synchronous: false },
];

const панель = () => screen.getByRole("complementary", { name: "Шаг" });
const строкаСвязи = () => screen.queryByText("Связь")?.parentElement ?? null;

async function открыть(d: ProcessDetail, editing = true) {
  vi.mocked(processesApi.get).mockResolvedValue(d);
  render(<ProcessCanvas id="p1" isArchitect editing={editing} onToggleEditing={vi.fn()} onChanged={vi.fn()} />);
  await userEvent.click(await screen.findByText("click-m1"));
  await waitFor(() => expect(панель()).toBeTruthy());
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(processesApi.directions).mockResolvedValue([] as never);
  vi.mocked(processesApi.updateMessage).mockResolvedValue({ id: "m1" } as never);
  vi.mocked(processesApi.messageDocs).mockResolvedValue({ default_node_id: null, docs: [] } as never);
  vi.mocked(processesApi.messageEdges).mockResolvedValue(СВЯЗИ as never);
});

describe("панель шага: выбор связи из нескольких подходящих", () => {
  it("шаг без выбранной связи так и говорит и предлагает выбрать", async () => {
    await открыть(detail(ЖДЁТ));

    expect(within(панель()).getByText("связь не выбрана")).toBeTruthy();
    const строка = строкаСвязи();
    expect(строка?.textContent).toContain("не выбрана");
    expect(within(строка as HTMLElement).getByRole("button", { name: "Выбрать" })).toBeTruthy();
  });

  it("список подходящих связей приходит с бэка: подпись, технология и концы", async () => {
    await открыть(detail(ЖДЁТ));

    await userEvent.click(within(строкаСвязи() as HTMLElement).getByRole("button", { name: "Выбрать" }));

    expect(processesApi.messageEdges).toHaveBeenCalledWith("p1", "m1");
    const x = await screen.findByRole("button", { name: /пишет X/ });
    expect(x.textContent).toContain("Kafka");
    // Общий путь обоих концов («Ярмарка») не повторяется: связи различает то, что после.
    expect(x.textContent).toContain("A / A1 → M");
    expect(x.textContent).not.toContain("Ярмарка");
    expect(x.querySelector("[title]")?.getAttribute("title")).toBe("Ярмарка / A / A1 → Ярмарка / M");
    expect(screen.getByRole("button", { name: /пишет Y/ })).toBeTruthy();
  });

  it("выбор пишет связь шага с версией и кладёт откат в историю", async () => {
    await открыть(detail(ЖДЁТ));
    await userEvent.click(within(строкаСвязи() as HTMLElement).getByRole("button", { name: "Выбрать" }));

    await userEvent.click(await screen.findByRole("button", { name: /пишет Y/ }));

    await waitFor(() => expect(processesApi.updateMessage).toHaveBeenCalledWith(
      "p1", "m1", { edge_id: "e2", base_version: 3 }));
    const запись = histPush.mock.calls[0][0];
    expect(запись.label).toBe("Связь шага");
    // Откат шага, который был без связи, снимает выбор, а не ставит чужую связь.
    await запись.undo();
    expect(processesApi.updateMessage).toHaveBeenLastCalledWith("p1", "m1", { edge_id: null });
    expect(screen.queryByRole("button", { name: /пишет X/ })).toBeNull(); // список свернулся
  });

  it("Escape сворачивает список, а панель шага остаётся", async () => {
    await открыть(detail(ЖДЁТ));
    await userEvent.click(within(строкаСвязи() as HTMLElement).getByRole("button", { name: "Выбрать" }));
    await screen.findByRole("button", { name: /пишет X/ });

    await userEvent.keyboard("{Escape}");

    expect(screen.queryByRole("button", { name: /пишет X/ })).toBeNull();
    expect(панель()).toBeTruthy();
  });

  it("при чтении выбранная связь видна подписью и концами, без кнопки", async () => {
    await открыть(detail(ВЫБРАНА), false);

    const строка = строкаСвязи();
    expect(строка?.textContent).toContain("пишет Y");
    expect(строка?.textContent).toContain("A / A2 → M");
    expect(within(строка as HTMLElement).queryByRole("button")).toBeNull();
  });

  it("у шага с единственной подходящей связью строки «Связь» нет", async () => {
    await открыть(detail({ ...ВЫБРАНА, edge_candidates: 1 }));

    expect(строкаСвязи()).toBeNull();
  });
});
