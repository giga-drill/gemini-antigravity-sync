// src/content/gemini-importer.ts — 将 Antigravity 导出的对话自动注入 Gemini 网页端

import type { ImportAntigravityChatRequest, ImportAntigravityChatResponse } from '@/types/messages';

const MAX_INLINE_FALLBACK_CHARS = 60_000;
const COMPOSER_WAIT_MS = 15_000;
const ATTACHMENT_WAIT_MS = 3_500;
const SEND_BUTTON_WAIT_MS = 8_000;

const COMPOSER_SELECTORS = [
  'rich-textarea div.ql-editor[contenteditable="true"]',
  'div.ql-editor[contenteditable="true"]',
  'rich-textarea [contenteditable="true"]',
  '[role="textbox"][contenteditable="true"]',
  'textarea[aria-label]',
  'textarea',
];

const SEND_BUTTON_SELECTORS = [
  'button.send-button',
  'button[data-test-id="send-button"]',
  'button[aria-label*="Send"]',
  'button[aria-label*="发送"]',
  'button[mattooltip*="Send"]',
  'button[mattooltip*="发送"]',
];

const DROPZONE_SELECTORS = [
  'input-area-v2',
  '.input-area-container',
  '.input-area',
  'rich-textarea',
];

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

function isVisible(el: HTMLElement): boolean {
  const style = window.getComputedStyle(el);
  if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') {
    return false;
  }
  const rect = el.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0;
}

function findComposer(): HTMLElement | null {
  for (const selector of COMPOSER_SELECTORS) {
    const candidates = Array.from(document.querySelectorAll<HTMLElement>(selector));
    for (const el of candidates) {
      if (isVisible(el)) {
        return el;
      }
    }
  }
  return null;
}

async function waitForComposer(timeoutMs: number): Promise<HTMLElement | null> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const composer = findComposer();
    if (composer) return composer;
    await sleep(200);
  }
  return null;
}

function findEnabledSendButton(): HTMLButtonElement | null {
  for (const selector of SEND_BUTTON_SELECTORS) {
    const buttons = Array.from(document.querySelectorAll<HTMLButtonElement>(selector));
    for (const btn of buttons) {
      if (!isVisible(btn)) continue;
      if (btn.disabled) continue;
      if (btn.getAttribute('aria-disabled') === 'true') continue;
      return btn;
    }
  }
  return null;
}

async function waitForEnabledSendButton(timeoutMs: number): Promise<HTMLButtonElement | null> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const btn = findEnabledSendButton();
    if (btn) return btn;
    await sleep(200);
  }
  return null;
}

function createMarkdownFile(markdown: string, filename: string): File {
  const safeName = (filename || 'antigravity-chat.md').trim() || 'antigravity-chat.md';
  const finalName = safeName.toLowerCase().endsWith('.md') ? safeName : `${safeName}.md`;
  return new File([markdown], finalName, { type: 'text/markdown' });
}

function hasAttachmentInDom(filename: string): boolean {
  const shortStem = filename.replace(/\.md$/i, '').slice(0, 24).toLowerCase();
  const inputRoots = [
    document.querySelector('input-area-v2'),
    document.querySelector('.input-area-container'),
    document.querySelector('.input-area'),
    document.body,
  ].filter((el): el is Element => el !== null);

  for (const root of inputRoots) {
    const previewNode = root.querySelector(
      'uploader-file-preview, file-preview, [data-test-id*="file-preview"], [data-test-id*="attachment"], .file-preview, .attachment-chip',
    );
    if (previewNode) {
      return true;
    }

    const removeBtn = root.querySelector(
      'button[aria-label*="Remove file"], button[aria-label*="Remove attachment"], button[aria-label*="移除文件"], button[aria-label*="删除文件"], button[aria-label*="取消上传"]',
    );
    if (removeBtn) {
      return true;
    }

    if (shortStem) {
      const chips = Array.from(root.querySelectorAll<HTMLElement>('[title], [aria-label], span, div'));
      for (const node of chips) {
        if (node.closest('rich-textarea, .ql-editor')) continue;
        const label = `${node.getAttribute('title') || ''} ${node.getAttribute('aria-label') || ''} ${node.textContent || ''}`.toLowerCase();
        if (label.includes(filename.toLowerCase()) || (shortStem.length >= 6 && label.includes(shortStem) && label.includes('.md'))) {
          return true;
        }
      }
    }
  }

  return false;
}

async function waitForAttachment(filename: string, timeoutMs: number): Promise<boolean> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (hasAttachmentInDom(filename)) {
      return true;
    }
    await sleep(200);
  }
  return false;
}

async function tryAttachViaFileInput(file: File): Promise<boolean> {
  const inputs = Array.from(document.querySelectorAll<HTMLInputElement>('input[type="file"]'));
  for (const input of inputs) {
    try {
      const dt = new DataTransfer();
      dt.items.add(file);
      input.files = dt.files;
      input.dispatchEvent(new Event('input', { bubbles: true }));
      input.dispatchEvent(new Event('change', { bubbles: true }));
      if (await waitForAttachment(file.name, 1_500)) {
        return true;
      }
    } catch {
      // Try next input or strategy.
    }
  }
  return false;
}

async function tryAttachViaPaste(composer: HTMLElement, file: File): Promise<boolean> {
  try {
    composer.focus();
    const dt = new DataTransfer();
    dt.items.add(file);
    const pasteEvent = new ClipboardEvent('paste', {
      bubbles: true,
      cancelable: true,
      clipboardData: dt,
    });
    composer.dispatchEvent(pasteEvent);
    return await waitForAttachment(file.name, 1_500);
  } catch {
    return false;
  }
}

async function tryAttachViaDrop(composer: HTMLElement, file: File): Promise<boolean> {
  const targets: HTMLElement[] = [composer];
  for (const selector of DROPZONE_SELECTORS) {
    const el = document.querySelector<HTMLElement>(selector);
    if (el && !targets.includes(el)) {
      targets.push(el);
    }
  }

  for (const target of targets) {
    try {
      const dt = new DataTransfer();
      dt.items.add(file);
      for (const eventType of ['dragenter', 'dragover', 'drop'] as const) {
        const dragEvent = new DragEvent(eventType, {
          bubbles: true,
          cancelable: true,
          dataTransfer: dt,
        });
        target.dispatchEvent(dragEvent);
      }
      if (await waitForAttachment(file.name, 1_500)) {
        return true;
      }
    } catch {
      // Try next drop target.
    }
  }

  return await waitForAttachment(file.name, ATTACHMENT_WAIT_MS / 2);
}

async function attachMarkdownFile(composer: HTMLElement, file: File): Promise<boolean> {
  if (await tryAttachViaFileInput(file)) return true;
  if (await tryAttachViaPaste(composer, file)) return true;
  if (await tryAttachViaDrop(composer, file)) return true;
  return false;
}

function setComposerText(composer: HTMLElement, text: string): void {
  composer.focus();

  if (composer instanceof HTMLTextAreaElement || composer instanceof HTMLInputElement) {
    composer.value = text;
    composer.dispatchEvent(new Event('input', { bubbles: true }));
    composer.dispatchEvent(new Event('change', { bubbles: true }));
    return;
  }

  try {
    const selection = window.getSelection();
    if (selection) {
      const range = document.createRange();
      range.selectNodeContents(composer);
      selection.removeAllRanges();
      selection.addRange(range);
    }
    const inserted = typeof document.execCommand === 'function' && document.execCommand('insertText', false, text);
    if (inserted && (composer.textContent || '').trim().length > 0) {
      composer.dispatchEvent(new Event('input', { bubbles: true }));
      return;
    }
  } catch {
    // Fall back to direct textContent mutation below.
  }

  composer.textContent = text;
  composer.dispatchEvent(
    new InputEvent('input', {
      bubbles: true,
      inputType: 'insertText',
      data: text,
    }),
  );
  composer.dispatchEvent(new Event('change', { bubbles: true }));
}

function buildInlineFallbackText(handoverPrompt: string, markdown: string): string {
  if (markdown.length <= MAX_INLINE_FALLBACK_CHARS) {
    return `${handoverPrompt}\n\n---\n\n${markdown}`;
  }
  const truncated = markdown.slice(0, MAX_INLINE_FALLBACK_CHARS);
  return `${handoverPrompt}\n\n[注：附件自动上传未生效，已内联前 ${MAX_INLINE_FALLBACK_CHARS} 字符]\n\n---\n\n${truncated}`;
}

function showImportToast(message: string): { update: (msg: string) => void; close: (delayMs?: number) => void } {
  const existing = document.getElementById('gce-antigravity-import-toast');
  existing?.remove();

  const el = document.createElement('div');
  el.id = 'gce-antigravity-import-toast';
  el.style.cssText = [
    'position:fixed',
    'left:50%',
    'bottom:24px',
    'transform:translateX(-50%)',
    'z-index:2147483647',
    'padding:12px 18px',
    'border-radius:999px',
    'background:rgba(15,23,42,0.9)',
    'color:#ffffff',
    'box-shadow:0 16px 40px rgba(15,23,42,0.28)',
    'font:600 13px/1.4 system-ui,-apple-system,Segoe UI,Roboto,sans-serif',
  ].join(';');
  el.textContent = message;
  document.body.appendChild(el);

  return {
    update(msg: string) {
      el.textContent = msg;
    },
    close(delayMs = 0) {
      if (delayMs > 0) {
        window.setTimeout(() => el.remove(), delayMs);
      } else {
        el.remove();
      }
    },
  };
}

export async function importAntigravityChatToGemini(
  payload: ImportAntigravityChatRequest,
): Promise<ImportAntigravityChatResponse> {
  const toast = showImportToast(`正在导入 Antigravity 对话「${payload.title}」…`);

  try {
    const composer = await waitForComposer(COMPOSER_WAIT_MS);
    if (!composer) {
      toast.close();
      return { success: false, error: 'Gemini input composer not found on page' };
    }

    const file = createMarkdownFile(payload.markdown, payload.filename);
    const attachedFile = await attachMarkdownFile(composer, file);

    const textToInsert = attachedFile
      ? payload.handoverPrompt
      : buildInlineFallbackText(payload.handoverPrompt, payload.markdown);
    setComposerText(composer, textToInsert);

    let sent = false;
    if (payload.autoSend !== false) {
      toast.update('正在发送到 Gemini…');
      await sleep(300);
      const sendBtn = await waitForEnabledSendButton(SEND_BUTTON_WAIT_MS);
      if (sendBtn) {
        sendBtn.click();
        sent = true;
      }
    }

    toast.update(
      sent
        ? `已将「${payload.title}」同步到 Gemini`
        : `已填充「${payload.title}」，请点击发送`,
    );
    toast.close(2_500);

    return {
      success: true,
      attachedFile,
      sent,
    };
  } catch (error) {
    toast.close();
    return {
      success: false,
      error: error instanceof Error ? error.message : String(error),
    };
  }
}
