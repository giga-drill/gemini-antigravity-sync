// src/popup/components/ExportPanel.tsx — 导出格式与存储选择

import { useTranslation } from 'react-i18next';

export interface AntigravityProjectOption {
  id: string;
  name: string;
  folder?: string;
}

interface Props {
  format: 'markdown' | 'pdf' | 'html' | 'txt';
  outputMode: 'download' | 'clipboard';
  theme: 'theme-notion' | 'theme-academic' | 'theme-script';
  disabled?: boolean;
  antigravityProjects?: AntigravityProjectOption[];
  defaultAntigravityProjectId?: string;
  selectedAntigravityProjectId?: string;
  projectsStatus?: 'loading' | 'ready' | 'offline';
  onFormatChange: (v: 'markdown' | 'pdf' | 'html' | 'txt') => void;
  onOutputModeChange: (v: 'download' | 'clipboard') => void;
  onThemeChange: (v: 'theme-notion' | 'theme-academic' | 'theme-script') => void;
  onAntigravityProjectChange?: (projectId: string) => void;
  onRefreshAntigravityProjects?: () => void;
}

export default function ExportPanel({
  format,
  outputMode,
  theme,
  disabled = false,
  antigravityProjects = [],
  defaultAntigravityProjectId = '',
  selectedAntigravityProjectId = '',
  projectsStatus = 'loading',
  onFormatChange,
  onOutputModeChange,
  onThemeChange,
  onAntigravityProjectChange,
  onRefreshAntigravityProjects,
}: Props) {
  const { t } = useTranslation();
  const isClipboardDisabled = format === 'pdf';
  const areControlsDisabled = disabled;
  const showAntigravityProject = format === 'markdown' && outputMode === 'download';
  const defaultProject = antigravityProjects.find((p) => p.id === defaultAntigravityProjectId);
  const selectedProject = antigravityProjects.find((p) => p.id === selectedAntigravityProjectId);

  return (
    <div className="space-y-2.5">
      {/* 格式选择 */}
      <div>
        <label className="popup-section-label">{t('popup.format')}</label>
        <div className="popup-option-grid popup-option-grid--compact">
          <FormatButton
            active={format === 'markdown'}
            onClick={() => onFormatChange('markdown')}
            label={t('popup.markdown')}
            icon="📝"
            disabled={areControlsDisabled}
          />
          <FormatButton
            active={format === 'pdf'}
            onClick={() => onFormatChange('pdf')}
            label={t('popup.pdf')}
            icon="📄"
            disabled={areControlsDisabled}
          />
          <FormatButton
            active={format === 'html'}
            onClick={() => onFormatChange('html')}
            label={t('popup.html') || 'HTML'}
            icon="🌐"
            disabled={areControlsDisabled}
          />
          <FormatButton
            active={format === 'txt'}
            onClick={() => onFormatChange('txt')}
            label={t('popup.txt') || 'TXT'}
            icon="🔤"
            disabled={areControlsDisabled}
          />
        </div>
      </div>

      {/* 输出方式 */}
      <div>
        <label className="popup-section-label">{t('popup.outputMode')}</label>
        <div className="popup-option-grid popup-option-grid--compact">
          <FormatButton
            active={outputMode === 'download'}
            onClick={() => onOutputModeChange('download')}
            label={t('popup.download')}
            icon="⬇️"
            disabled={areControlsDisabled}
          />
          <FormatButton
            active={outputMode === 'clipboard'}
            onClick={() => onOutputModeChange('clipboard')}
            label={t('popup.clipboard')}
            icon="📋"
            disabled={areControlsDisabled || isClipboardDisabled}
            className={isClipboardDisabled ? 'disabled' : ''}
          />
        </div>
      </div>

      {showAntigravityProject && (
        <div>
          <div className="flex items-center justify-between mb-1">
            <label htmlFor="select-antigravity-project" className="popup-section-label mb-0">
              {t('popup.antigravityProject')}
            </label>
            {onRefreshAntigravityProjects && (
              <button
                type="button"
                onClick={onRefreshAntigravityProjects}
                disabled={areControlsDisabled || projectsStatus === 'loading'}
                title={t('popup.refreshProjects')}
                className="text-xs text-blue-500 hover:underline disabled:opacity-50"
              >
                ↻
              </button>
            )}
          </div>
          <select
            id="select-antigravity-project"
            value={selectedAntigravityProjectId}
            disabled={areControlsDisabled}
            onChange={(e) => onAntigravityProjectChange?.(e.target.value)}
            title={selectedProject?.folder || defaultProject?.folder || ''}
            className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-800 focus:border-blue-500 focus:outline-none disabled:opacity-60"
          >
            <option value="">
              {defaultProject
                ? `${t('popup.antigravityProjectDefault')} (${defaultProject.name})`
                : t('popup.antigravityProjectDefault')}
            </option>
            {antigravityProjects.map((proj) => (
              <option key={proj.id} value={proj.id}>
                {proj.name}
              </option>
            ))}
          </select>
          {projectsStatus === 'offline' && (
            <p className="mt-1 text-[11px] text-amber-600">{t('popup.antigravityProjectOffline')}</p>
          )}
          {selectedProject?.folder && (
            <p className="mt-1 truncate text-[11px] text-slate-500" title={selectedProject.folder}>
              {selectedProject.folder}
            </p>
          )}
        </div>
      )}

      {format === 'pdf' && (
        <div>
          <label className="popup-section-label">{t('popup.theme') || 'Theme'}</label>
          <div className="popup-option-grid popup-option-grid--theme">
            <FormatButton
              active={theme === 'theme-notion'}
              onClick={() => onThemeChange('theme-notion')}
              label={t('popup.themeNotion') || 'Notion 风格'}
              icon="🧊"
              stacked
              disabled={areControlsDisabled}
            />
            <FormatButton
              active={theme === 'theme-academic'}
              onClick={() => onThemeChange('theme-academic')}
              label={t('popup.themeAcademic') || '学术论文风格'}
              icon="📚"
              stacked
              disabled={areControlsDisabled}
            />
            <FormatButton
              active={theme === 'theme-script'}
              onClick={() => onThemeChange('theme-script')}
              label={t('popup.themeScript') || '对话剧本风格'}
              icon="🎭"
              stacked
              disabled={areControlsDisabled}
            />
          </div>
        </div>
      )}
    </div>
  );
}

function FormatButton({
  active,
  onClick,
  label,
  icon,
  disabled = false,
  title,
  className = '',
  stacked = false,
}: {
  active: boolean;
  onClick: () => void;
  label: string;
  icon: string;
  disabled?: boolean;
  title?: string;
  className?: string;
  stacked?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      title={title}
      className={`option-btn ${active ? 'active' : ''} ${stacked ? 'option-btn--stacked' : ''} ${className}`.trim()}
    >
      <span className="option-btn__icon">{icon}</span>
      <span className="option-btn__label">{label}</span>
    </button>
  );
}
