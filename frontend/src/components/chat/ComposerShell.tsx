import { forwardRef, type ChangeEvent, type ClipboardEvent, type CSSProperties, type DragEvent, type KeyboardEvent, type ReactNode } from "react";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";

/**
 * The rounded-pill message composer shell shared by ChatPane (Workspace,
 * and AssistantDrawer) and TelegramPane -- factored out (2026-08-06,
 * Marcelo: "ele iria ser fatorado e adiciona as funcionalidades em um só
 * componente") so the chats can never visually drift apart, since they
 * share the exact same container + textarea markup. (Its first other user,
 * the Workspace's Canais room, was removed on 2026-12-11.)
 *
 * Deliberately only the shell (container, textarea, drag-and-drop
 * chrome), not the full composer behavior set (attach menu, @/#/$/!
 * mention pickers, slash commands, voice recording) -- those stay
 * context-specific to each caller. Callers slot their own buttons/popups in via `leading`
 * (rendered before the textarea, e.g. an attach button + its popups) and
 * `trailing` (after it, e.g. agent pill, mic, voice, send).
 */
export const ComposerShell = forwardRef<
  HTMLTextAreaElement,
  {
    value: string;
    onChange: (e: ChangeEvent<HTMLTextAreaElement>) => void;
    onKeyDown?: (e: KeyboardEvent<HTMLTextAreaElement>) => void;
    onPaste?: (e: ClipboardEvent<HTMLTextAreaElement>) => void;
    placeholder?: string;
    leading?: ReactNode;
    trailing?: ReactNode;
    dragActive?: boolean;
    dropHint?: ReactNode;
    onDragEnter?: (e: DragEvent<HTMLDivElement>) => void;
    onDragOver?: (e: DragEvent<HTMLDivElement>) => void;
    onDragLeave?: (e: DragEvent<HTMLDivElement>) => void;
    onDrop?: (e: DragEvent<HTMLDivElement>) => void;
    /** Per-caller textarea classes (ChatPane's auto-grows: min-h-0,
     * overflow-y-auto, capped via `style.maxHeight`). Appended to (not
     * replacing) the shared base classes. */
    textareaClassName?: string;
    textareaStyle?: CSSProperties;
  }
>(function ComposerShell(
  {
    value,
    onChange,
    onKeyDown,
    onPaste,
    placeholder,
    leading,
    trailing,
    dragActive,
    dropHint,
    onDragEnter,
    onDragOver,
    onDragLeave,
    onDrop,
    textareaClassName,
    textareaStyle,
  },
  ref
) {
  return (
    <div
      className={cn(
        // Below md the row wraps: the textarea takes a full-width first line
        // and the leading/trailing buttons share a second one. Kept on one
        // row the buttons left the textarea a few pixels wide on a phone
        // (the placeholder rendered one letter per line). max-md: variants
        // only, so desktop and the AssistantDrawer stay exactly as before.
        "relative flex items-end gap-1 rounded-3xl border max-md:flex-wrap bg-muted/50 px-2 py-1.5 transition-colors",
        dragActive ? "border-primary bg-primary/10 ring-2 ring-primary/30" : "border-border"
      )}
      onDragEnter={onDragEnter}
      onDragOver={onDragOver}
      onDragLeave={onDragLeave}
      onDrop={onDrop}
    >
      {dragActive && dropHint && (
        <div className="pointer-events-none absolute inset-0 z-20 flex items-center justify-center rounded-3xl bg-background/90 text-sm font-medium text-primary">
          {dropHint}
        </div>
      )}
      {leading}
      <Textarea
        ref={ref}
        value={value}
        onChange={onChange}
        onKeyDown={onKeyDown}
        onPaste={onPaste}
        placeholder={placeholder}
        rows={1}
        style={textareaStyle}
        className={cn(
          // max-md:text-base: iOS Safari zooms the page into any input
          // under 16px on focus, which on a phone never zooms back out.
          "min-h-[36px] flex-1 resize-none border-0 bg-transparent px-2 py-1.5 shadow-none focus-visible:ring-0 focus-visible:ring-offset-0 max-md:order-first max-md:basis-full max-md:text-base",
          textareaClassName
        )}
      />
      {/* Pushes `trailing` to the right edge of the wrapped second row. */}
      <div className="hidden flex-1 max-md:block" aria-hidden />
      {trailing}
    </div>
  );
});
