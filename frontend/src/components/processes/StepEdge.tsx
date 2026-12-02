// Связь под шагом в панели шага: значение строки «Связь» и выбор из подходящих связей.
// Сам шаг встаёт только на ЕДИНСТВЕННУЮ подходящую связь (правило бэка, channel_index):
// из нескольких (связи двух компонентов одного контейнера, рабочий канал и поток ошибок)
// выбирает человек. Список подходящих считает бэк, вторая реализация здесь разошлась бы
// с автоподбором.
import { useEffect, useState } from "react";
import { processesApi } from "../../api/processes";
import type { ProcessMessage, StepEdge } from "../../types";

const full = (source: string, target: string) => `${source} → ${target}`;

// Концы связи для глаз: общий для обоих концов путь (система, где живут оба) не
// повторяется, связи различает то, что после него. Полный путь — в подсказке.
function ends(source: string, target: string): string {
  const s = source.split(" / ");
  const t = target.split(" / ");
  let k = 0;
  while (k < s.length - 1 && k < t.length - 1 && s[k] === t[k]) k++;
  return full(s.slice(k).join(" / "), t.slice(k).join(" / "));
}

interface ValueProps {
  msg: ProcessMessage;
  // Кнопка выбора: только в правке и пока список не открыт.
  canPick: boolean;
  onPick: () => void;
}

/** Значение строки «Связь»: подпись связи и её концы в схеме. */
export function StepEdgeValue({ msg, canPick, onPick }: ValueProps) {
  const src = msg.edge_source_path;
  const tgt = msg.edge_target_path;
  const path = src && tgt ? ends(src, tgt) : null;
  const title = src && tgt ? full(src, tgt) : undefined;
  return (
    <>
      {msg.edge_id ? (
        <>
          <span title={msg.edge_label ? undefined : title}>{msg.edge_label || path}</span>
          {msg.edge_label && path && <span className="sp-path" title={title}>{path}</span>}
        </>
      ) : (
        <span className="ds-empty">не выбрана</span>
      )}
      {canPick && (
        <span className="sp-doc-acts">
          <button type="button" className="sp-quiet" onClick={onPick}>
            {msg.edge_id ? "Изменить" : "Выбрать"}
          </button>
        </span>
      )}
    </>
  );
}

interface PickerProps {
  processId: string;
  msg: ProcessMessage;
  onChoose: (edgeId: string) => void;
  onClose: () => void;
}

/** Подходящие шагу связи списком; выбор записывает связь шага. */
export function StepEdgePicker({ processId, msg, onChoose, onClose }: PickerProps) {
  // Ответ привязан к шагу (key): пока он не совпал с открытым шагом, список грузится.
  // Так нет сброса состояния в эффекте при смене шага.
  const key = `${msg.id}:${msg.version}`;
  const [loaded, setLoaded] = useState<{ key: string; edges: StepEdge[] | null } | null>(null);
  useEffect(() => {
    let alive = true;
    processesApi.messageEdges(processId, msg.id)
      .then((edges) => { if (alive) setLoaded({ key, edges }); })
      .catch(() => { if (alive) setLoaded({ key, edges: null }); });
    return () => { alive = false; };
  }, [processId, msg.id, key]);
  const ready = loaded !== null && loaded.key === key;
  const edges = ready ? loaded.edges : null;
  const current = edges?.findIndex((e) => e.edge_id === msg.edge_id) ?? -1;

  return (
    <div className="sp-picker">
      <div className="sp-picker-head">
        <span className="sp-picker-title">Подходящие связи</span>
        <button type="button" className="sp-quiet" onClick={onClose}>свернуть</button>
      </div>
      <div className="sp-list">
        {!ready && <div className="sp-list-empty">Загружаем</div>}
        {ready && edges === null && <div className="sp-list-empty">Не удалось загрузить связи</div>}
        {edges !== null && edges.length === 0 && (
          <div className="sp-list-empty">Подходящих связей в схеме нет</div>
        )}
        {edges?.map((e, i) => {
          const path = ends(e.source_path, e.target_path);
          const title = full(e.source_path, e.target_path);
          return (
            <button
              key={e.edge_id}
              type="button"
              className={"sp-row" + (i === current ? " is-current" : "")}
              // Фокус — на выбранной связи, иначе на первой: по списку ходят клавишей Tab.
              autoFocus={i === Math.max(current, 0)}
              onClick={() => onChoose(e.edge_id)}
            >
              <span className="sp-row-top">
                <span className="sp-row-name">{e.label || <span className="ds-empty">без подписи</span>}</span>
                {e.technology && <span className="sp-row-note">{e.technology}</span>}
              </span>
              <span className="sp-row-path" title={title}>{path}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
