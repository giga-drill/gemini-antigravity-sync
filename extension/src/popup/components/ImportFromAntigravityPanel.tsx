// src/popup/components/ImportFromAntigravityPanel.tsx — 从 Antigravity 同步会话回 Gemini

import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { AntigravityProjectOption } from './ExportPanel';

export interface AntigravityConversationOption {
  id: string;
  title: string;
  projectId: string;
  projectName: string;
  createTime: string;
  hasTranscript: boolean;
}

interface Props {
  projects: AntigravityProjectOption[];
  selectedProjectId: string;
  conversations: AntigravityConversationOption[];
  selectedConversationId: string;
  status: 'loading' | 'ready' | 'offline' | 'error';
  errorMessage?: string;
  disabled?: boolean;
  onProjectFilterChange: (projectId: string) => void;
  onSelectConversation: (conversationId: string) => void;
  onRefresh: () => void;
}

function formatShortDate(iso: string): string {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  const hours = String(date.getHours()).padStart(2, '0');
  const minutes = String(date.getMinutes()).padStart(2, '0');
  return `${month}-${day} ${hours}:${minutes}`;
}

export default function ImportFromAntigravityPanel({
  projects,
  selectedProjectId,
  conversations,
  selectedConversationId,
  status,
  errorMessage = '',
  disabled = false,
  onProjectFilterChange,
  onSelectConversation,
  onRefresh,
}: Props) {
  const { t } = useTranslation();
  const [searchQuery, setSearchQuery] = useState('');

  const filteredConversations = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return conversations;
    return conversations.filter(
      (c) =>
        c.title.toLowerCase().includes(q) ||
        c.projectName.toLowerCase().includes(q) ||
        c.id.toLowerCase().includes(q),
    );
  }, [conversations, searchQuery]);

  return (
    <div className="space-y-2.5">
      {/* 项目筛选 */}
      <div>
        <div className="flex items-center justify-between mb-1">
          <label htmlFor="select-agy-source-project" className="popup-section-label mb-0">
            {t('popup.agySourceProject')}
          </label>
          <button
            type="button"
            onClick={onRefresh}
            disabled={disabled || status === 'loading'}
            title={t('popup.refreshConversations')}
            className="text-xs text-blue-500 hover:underline disabled:opacity-50"
          >
            ↻
          </button>
        </div>
        <select
          id="select-agy-source-project"
          value={selectedProjectId}
          disabled={disabled}
          onChange={(e) => onProjectFilterChange(e.target.value)}
          className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-800 focus:border-blue-500 focus:outline-none disabled:opacity-60"
        >
          <option value="">{t('popup.agyAllProjects')}</option>
          {projects.map((proj) => (
            <option key={proj.id} value={proj.id}>
              {proj.name}
            </option>
          ))}
        </select>
      </div>

      {/* 搜索框 */}
      <div>
        <input
          id="input-agy-conversation-search"
          type="text"
          value={searchQuery}
          disabled={disabled}
          onChange={(e) => setSearchQuery(e.target.value)}
          placeholder={t('popup.agySearchPlaceholder')}
          className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-800 placeholder:text-slate-400 focus:border-blue-500 focus:outline-none disabled:opacity-60"
        />
      </div>

      {/* 会话列表 */}
      <div>
        <label className="popup-section-label">{t('popup.agySelectConversation')}</label>
        {status === 'offline' ? (
          <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5 text-xs text-amber-800">
            {t('popup.agySidecarOffline')}
          </div>
        ) : status === 'error' ? (
          <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-xs text-red-700">
            {errorMessage || t('popup.agyLoadFailed')}
          </div>
        ) : status === 'loading' && conversations.length === 0 ? (
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-4 text-center text-xs text-slate-500">
            {t('popup.agyLoadingConversations')}
          </div>
        ) : filteredConversations.length === 0 ? (
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-4 text-center text-xs text-slate-500">
            {t('popup.agyNoConversations')}
          </div>
        ) : (
          <div
            id="agy-conversation-list"
            className="max-h-52 overflow-y-auto space-y-1.5 pr-0.5"
          >
            {filteredConversations.map((conv) => {
              const isSelected = conv.id === selectedConversationId;
              const isItemDisabled = disabled || !conv.hasTranscript;
              return (
                <button
                  key={conv.id}
                  type="button"
                  data-conversation-id={conv.id}
                  disabled={isItemDisabled}
                  onClick={() => onSelectConversation(conv.id)}
                  className={`w-full text-left rounded-lg border px-2.5 py-2 transition-colors ${
                    isSelected
                      ? 'border-blue-500 bg-blue-50/90 text-blue-900'
                      : 'border-slate-200 bg-white text-slate-800 hover:border-blue-300 hover:bg-slate-50'
                  } ${isItemDisabled ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer'}`}
                >
                  <div className="truncate text-xs font-semibold leading-snug" title={conv.title}>
                    {conv.title}
                  </div>
                  <div className="mt-1 flex items-center justify-between gap-2 text-[11px] text-slate-500">
                    <span className="truncate">
                      {conv.projectName || t('popup.agyNoProject')}
                      {!conv.hasTranscript ? ` · ${t('popup.agyNoTranscript')}` : ''}
                    </span>
                    <span className="shrink-0">{formatShortDate(conv.createTime)}</span>
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>

      <p className="scope-hint">{t('popup.agySyncHint')}</p>
    </div>
  );
}
