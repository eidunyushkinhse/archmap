// Чип сломанного шага говорит, ЧЕМ он сломан.
//
// Поломки две, и чинятся они по-разному: связь удалили из схемы (шаг повис,
// «Восстановить связи» умеет вернуть ему канал) либо канал стал асинхронным и
// потерял плечо «ответ» (связь на месте, подхватывать нечего). Один текст на оба
// случая врал бы в половине из них.
import { cleanup, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import SequenceDiagram from "../processes/SequenceDiagram";
import { toSeqMessages } from "../processes/sequence/fromDetail";
import type { ProcessMessage } from "../../types";
import type { SeqMessage, SeqParticipant } from "../processes/sequence/layout";

const P = (id: string): SeqParticipant =>
  ({ id, name: id.toUpperCase(), shape: "service", external: false, status: "existing", role: null }) as SeqParticipant;

const M = (over: Partial<SeqMessage>): SeqMessage =>
  ({ id: "m0", r: 0, n: 1, from: "a", to: "b", kind: "return", label: "ответ",
     tech: null, valid: true, invalidReason: null, ...over }) as SeqMessage;

const diagram = (m: SeqMessage) =>
  render(<SequenceDiagram participants={[P("a"), P("b")]} messages={[m]} ghost />);

describe("чип сломанного шага", () => {
  it("связь не выбрана из нескольких подходящих — так и сказано, а не «удалена»", () => {
    diagram(M({ kind: "async", valid: false, invalidReason: "not_chosen" }));

    expect(screen.getByText("связь не выбрана")).toBeTruthy();
  });

  it("подходящей связи нет — «связи нет», и так же у пустой связи из старых версий", () => {
    diagram(M({ kind: "async", valid: false, invalidReason: "no_edge" }));
    expect(screen.getByText("связи нет")).toBeTruthy();
    cleanup();

    diagram(M({ kind: "async", valid: false, invalidReason: "edge_deleted" }));
    expect(screen.getByText("связи нет")).toBeTruthy();
  });

  it("пропавшее плечо названо своим именем", () => {
    diagram(M({ valid: false, invalidReason: "leg_gone" }));

    expect(screen.getByText("связь без ответа")).toBeTruthy();
    expect(screen.queryByText("связи нет")).toBeNull();
  });

  it("у целого шага чипа нет", () => {
    diagram(M({}));

    expect(screen.queryByText("связи нет")).toBeNull();
    expect(screen.queryByText("связь не выбрана")).toBeNull();
    expect(screen.queryByText("связь без ответа")).toBeNull();
  });

  it("причина доезжает из контракта в презентационную модель", () => {
    // Иначе диаграмма получала бы undefined и молча показывала «связи нет».
    const out = toSeqMessages([
      { id: "m1", order: 0, edge_id: "e1", leg: "return", kind: "return", caption: "ответ",
        technology: null, from_participant_id: "pb", to_participant_id: "pa",
        valid: false, invalid_reason: "leg_gone" } as unknown as ProcessMessage,
    ]);

    expect(out[0].invalidReason).toBe("leg_gone");
  });
});
