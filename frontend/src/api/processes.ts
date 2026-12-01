import { api } from "./client";
import type {
  BindResult,
  ReattachResult,
  Channel,
  ExportResponse,
  MessageDocCatalog,
  StepEdge,
  FragmentCreate,
  FragmentUpdate,
  MessageCreate,
  MessageDirection,
  MessageUpdate,
  ParticipantCreate,
  ProcessCreate,
  ProcessDetail,
  ProcessFragment,
  ProcessImportApply,
  ProcessImportIn,
  ProcessImportPreview,
  ProcessImportResult,
  ProcessListItem,
  ProcessMessage,
  ProcessParticipant,
  ProcessReplaceResult,
  ProcessUpdate,
} from "../types";

// Клиент бизнес-процессов. Раскладку диаграммы считаем на фронте; бизнес-логику
// (легальность плеч) не дублируем — доверяем бэку, ошибку показываем.
export const processesApi = {
  list: (): Promise<ProcessListItem[]> => api.get<ProcessListItem[]>(`/processes`),
  get: (id: string): Promise<ProcessDetail> => api.get<ProcessDetail>(`/processes/${id}`),
  create: (body: ProcessCreate): Promise<ProcessDetail> =>
    api.post<ProcessDetail>(`/processes`, body),
  update: (id: string, body: ProcessUpdate): Promise<ProcessDetail> =>
    api.patch<ProcessDetail>(`/processes/${id}`, body),
  remove: (id: string): Promise<void> => api.delete(`/processes/${id}`),

  // Участники
  addParticipant: (id: string, body: ParticipantCreate): Promise<ProcessParticipant> =>
    api.post<ProcessParticipant>(`/processes/${id}/participants`, body),
  // Привязка непривязанного участника к узлу схемы (node_id = null — снятие, для undo).
  bindParticipant: (id: string, participantId: string, nodeId: string | null): Promise<BindResult> =>
    api.patch<BindResult>(`/processes/${id}/participants/${participantId}`, { node_id: nodeId }),
  removeParticipant: (id: string, participantId: string): Promise<void> =>
    api.delete(`/processes/${id}/participants/${participantId}`),
  reorderParticipants: (id: string, ids: string[]): Promise<ProcessParticipant[]> =>
    api.patch<ProcessParticipant[]>(`/processes/${id}/participants/reorder`, { ids }),

  // Сообщения
  addMessage: (id: string, body: MessageCreate): Promise<ProcessMessage> =>
    api.post<ProcessMessage>(`/processes/${id}/messages`, body),
  updateMessage: (id: string, messageId: string, body: MessageUpdate): Promise<ProcessMessage> =>
    api.patch<ProcessMessage>(`/processes/${id}/messages/${messageId}`, body),
  removeMessage: (id: string, messageId: string): Promise<void> =>
    api.delete(`/processes/${id}/messages/${messageId}`),
  // Новый порядок шагов одной транзакцией: ids сверху вниз → order 0..N-1. Бэк
  // требует ПОЛНЫЙ перечень (по позициям фрагменты держат свой диапазон).
  reorderMessages: (id: string, ids: string[]): Promise<ProcessMessage[]> =>
    api.patch<ProcessMessage[]>(`/processes/${id}/messages/reorder`, { ids }),

  // Фрагменты (свободный слой)
  addFragment: (id: string, body: FragmentCreate): Promise<ProcessFragment> =>
    api.post<ProcessFragment>(`/processes/${id}/fragments`, body),
  updateFragment: (id: string, fragmentId: string, body: FragmentUpdate): Promise<ProcessFragment> =>
    api.patch<ProcessFragment>(`/processes/${id}/fragments/${fragmentId}`, body),
  removeFragment: (id: string, fragmentId: string): Promise<void> =>
    api.delete(`/processes/${id}/fragments/${fragmentId}`),

  // Восстановление связей для повисших шагов процесса — после правки схемы. detach —
  // компенсация для undo: отцепляет ровно то, что прицепил подхват.
  reattach: (id: string): Promise<ReattachResult> =>
    api.post<ReattachResult>(`/processes/${id}/reattach`, {}),
  detachMessages: (id: string, ids: string[]): Promise<void> =>
    api.post(`/processes/${id}/messages/detach`, { ids }),

  // Импорт процесса из mermaid: превью ничего не пишет, применение создаёт НОВЫЙ
  // процесс, замена переписывает содержимое существующего.
  importPreview: (body: ProcessImportIn): Promise<ProcessImportPreview> =>
    api.post<ProcessImportPreview>(`/processes/import/preview`, body),
  importProcess: (body: ProcessImportApply): Promise<ProcessImportResult> =>
    api.post<ProcessImportResult>(`/processes/import`, body),
  // Замена содержимого процесса диаграммой: id и область остаются, перед заменой бэкенд
  // сохраняет версию проекта (её номер в ответе). Привязка шага к схеме логики
  // переживает замену только строкой `%% archmap-doc` перед шагом.
  replaceProcess: (id: string, body: ProcessImportApply): Promise<ProcessReplaceResult> =>
    api.post<ProcessReplaceResult>(`/processes/${id}/import`, body),

  // Композитор: каналы между парой участников (узлы a и b)
  channels: (id: string, a: string, b: string): Promise<Channel[]> =>
    api.get<Channel[]>(`/processes/${id}/channels?a=${a}&b=${b}`),
  // Куда МОЖНО завести сообщение — сразу по всем парам участников. Считает бэк:
  // проекция концов связи через предков живёт там, и вторая реализация на клиенте
  // неизбежно разошлась бы с валидатором.
  directions: (id: string): Promise<MessageDirection[]> =>
    api.get<MessageDirection[]>(`/processes/${id}/directions`),

  // Чем можно задокументировать шаг: схемы поддеревьев обоих участников плюс
  // владелец для подстановки. Считает бэк — правило владельца доменное, и вторая
  // его реализация здесь разошлась бы с первой (та же причина, что у directions).
  messageDocs: (id: string, messageId: string): Promise<MessageDocCatalog> =>
    api.get<MessageDocCatalog>(`/processes/${id}/messages/${messageId}/docs`),

  // Связи, на которые можно поставить шаг. Сам шаг встаёт только на единственную
  // подходящую, из нескольких выбирают правкой шага (edge_id). Правило подбора — на
  // бэке, тем же расчётом, что у ввоза и «Восстановить связи».
  messageEdges: (id: string, messageId: string): Promise<StepEdge[]> =>
    api.get<StepEdge[]>(`/processes/${id}/messages/${messageId}/edges`),

  // Экспорт процесса в Mermaid. Конвертер живёт НА БЭКЕ единственной реализацией
  // (Ф2 архива, решение Р2): прежний фронтовый toMermaid.ts удалён — кнопка,
  // архив и MCP зовут одну и ту же ручку.
  exportMermaid: (id: string): Promise<ExportResponse> =>
    api.get<ExportResponse>(`/processes/${id}/export`),

  // Дублирование процесса — СЕРВЕРНАЯ ручка (одна транзакция, строки пишутся
  // напрямую). Прежняя фронтовая оркестрация поверх публичных ручек теряла всё, что
  // те сознательно отвергают (участник без узла, повисший шаг, ответ на ставшем
  // асинхронным канале), а фрагмент мог свалить копирование на полпути, оставив
  // полусобранную копию. Ослаблять публичные ручки нельзя — их 422 это инварианты.
  duplicate: (id: string): Promise<ProcessDetail> =>
    api.post<ProcessDetail>(`/processes/${id}/duplicate`, {}),
};
