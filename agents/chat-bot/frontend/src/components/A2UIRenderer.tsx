// Trusted A2UI renderer: turns validated card JSON into native controls.
import {
  Component,
  Fragment,
  useEffect,
  useRef,
  useState,
  type ErrorInfo,
  type ReactNode,
} from "react";
import type { A2UIAction, A2UIMessage } from "../types";
import { ChoiceArt } from "./ChoiceArt";
import { CheckIcon } from "./Icons";
import { MarkdownText } from "./MarkdownText";

interface ComponentDef {
  id: string;
  component: string;
  [key: string]: unknown;
}

interface SurfaceState {
  id: string;
  catalogId?: string;
  components: Record<string, ComponentDef>;
  dataModel: unknown;
}

interface A2UIRendererProps {
  messages: A2UIMessage[];
  onAction: (action: A2UIAction & { surface_id?: string }) => Promise<void> | void;
  disabled?: boolean;
}

type Binding = { "@path": string };

// True for {"@path": ...} data-binding objects.
function isBinding(value: unknown): value is Binding {
  return (
    typeof value === "object" &&
    value !== null &&
    !Array.isArray(value) &&
    Object.keys(value).length === 1 &&
    typeof (value as Record<string, unknown>)["@path"] === "string"
  );
}

// Deep-copy JSON-ish data so React state stays immutable.
function cloneJson<T>(value: T): T {
  if (value === undefined) return value;
  return JSON.parse(JSON.stringify(value)) as T;
}

// Split a JSON Pointer path into its segments.
function pointerParts(path: string): string[] {
  if (!path || path === "/") return [];
  return path
    .split("/")
    .slice(1)
    .map((part) => part.replace(/~1/g, "/").replace(/~0/g, "~"));
}

// Read a value out of the data model by path.
function getByPath(data: unknown, path: string): unknown {
  const parts = pointerParts(path);
  let current: unknown = data;
  for (const part of parts) {
    if (current === null || current === undefined) return undefined;
    if (Array.isArray(current)) {
      const index = Number(part);
      current = Number.isInteger(index) ? current[index] : undefined;
    } else if (typeof current === "object") {
      current = (current as Record<string, unknown>)[part];
    } else {
      return undefined;
    }
  }
  return current;
}

// Return a new data model with one path set (immutable update).
function setByPath(data: unknown, path: string, value: unknown): unknown {
  const parts = pointerParts(path);
  if (!parts.length) return cloneJson(value);
  const root: unknown =
    data !== null && typeof data === "object"
      ? cloneJson(data)
      : {};
  let current = root as Record<string, unknown> | unknown[];
  for (let index = 0; index < parts.length - 1; index += 1) {
    const part = parts[index];
    const nextPart = parts[index + 1];
    if (Array.isArray(current)) {
      const position = Number(part);
      if (!Number.isInteger(position) || position < 0) return root;
      if (
        current[position] === null ||
        typeof current[position] !== "object"
      ) {
        current[position] = /^\d+$/.test(nextPart) ? [] : {};
      }
      current = current[position] as Record<string, unknown> | unknown[];
    } else {
      const existing = current[part];
      if (existing === null || typeof existing !== "object") {
        current[part] = /^\d+$/.test(nextPart) ? [] : {};
      }
      current = current[part] as Record<string, unknown> | unknown[];
    }
  }
  const last = parts[parts.length - 1];
  if (Array.isArray(current)) {
    const position = Number(last);
    if (Number.isInteger(position) && position >= 0) {
      current[position] = cloneJson(value);
    }
  } else {
    current[last] = cloneJson(value);
  }
  return root;
}

// Resolve a binding to its value, or pass literals through.
function resolveValue(value: unknown, dataModel: unknown): unknown {
  return isBinding(value) ? getByPath(dataModel, value["@path"]) : value;
}

// Deep-resolve bindings inside an action context object.
function resolveContext(value: unknown, dataModel: unknown): unknown {
  if (isBinding(value)) {
    const resolved = getByPath(dataModel, value["@path"]);
    return resolved === undefined ? null : resolved;
  }
  if (Array.isArray(value)) {
    return value.map((item) => resolveContext(item, dataModel));
  }
  if (value !== null && typeof value === "object") {
    const result: Record<string, unknown> = {};
    for (const [key, item] of Object.entries(value as Record<string, unknown>)) {
      result[key] = resolveContext(item, dataModel);
    }
    return result;
  }
  return value;
}

// Keep only well-formed component definitions from a payload.
function componentsFromList(value: unknown): ComponentDef[] {
  if (!Array.isArray(value)) return [];
  return value.filter(
    (item): item is ComponentDef =>
      typeof item === "object" &&
      item !== null &&
      typeof (item as ComponentDef).id === "string" &&
      typeof (item as ComponentDef).component === "string",
  );
}

// Apply one A2UI message to the surfaces list (create/update/delete).
function applyMessage(surfaces: SurfaceState[], message: A2UIMessage): SurfaceState[] {
  if (!message || typeof message !== "object") return surfaces;
  if (message.createSurface && typeof message.createSurface === "object") {
    const payload = message.createSurface as Record<string, unknown>;
    const id = payload.surfaceId;
    if (typeof id !== "string") return surfaces;
    const components: Record<string, ComponentDef> = {};
    for (const component of componentsFromList(payload.components)) {
      components[component.id] = cloneJson(component);
    }
    const dataModel =
      payload.dataModel && typeof payload.dataModel === "object"
        ? cloneJson(payload.dataModel)
        : {};
    const next: SurfaceState = {
      id,
      catalogId:
        typeof payload.catalogId === "string" ? payload.catalogId : undefined,
      components,
      dataModel,
    };
    return [...surfaces.filter((surface) => surface.id !== id), next];
  }
  if (message.updateComponents && typeof message.updateComponents === "object") {
    const payload = message.updateComponents as Record<string, unknown>;
    const id = payload.surfaceId;
    const incoming = componentsFromList(payload.components);
    if (typeof id !== "string" || !incoming.length) return surfaces;
    return surfaces.map((surface) => {
      if (surface.id !== id) return surface;
      const components = { ...surface.components };
      for (const component of incoming) {
        components[component.id] = cloneJson(component);
      }
      return { ...surface, components };
    });
  }
  if (message.updateDataModel && typeof message.updateDataModel === "object") {
    const payload = message.updateDataModel as Record<string, unknown>;
    const id = payload.surfaceId;
    if (typeof id !== "string") return surfaces;
    const path = typeof payload.path === "string" ? payload.path : "/";
    return surfaces.map((surface) =>
      surface.id === id
        ? {
            ...surface,
            dataModel: setByPath(surface.dataModel, path, payload.value),
          }
        : surface,
    );
  }
  if (message.deleteSurface && typeof message.deleteSurface === "object") {
    const payload = message.deleteSurface as Record<string, unknown>;
    const id = payload.surfaceId;
    if (typeof id !== "string") return surfaces;
    return surfaces.filter((surface) => surface.id !== id);
  }
  return surfaces;
}

// Card button that resolves its action context and calls back.
function ActionButton({
  component,
  surface,
  disabled,
  onAction,
}: {
  component: ComponentDef;
  surface: SurfaceState;
  disabled: boolean;
  onAction: A2UIRendererProps["onAction"];
}): ReactNode {
  const [busy, setBusy] = useState(false);
  const action = component.action as
    | { event?: { name?: unknown; context?: unknown } }
    | undefined;
  const eventName = action?.event?.name;
  const label = typeof component.label === "string" ? component.label : "Continue";
  const variant =
    typeof component.variant === "string" ? component.variant : "primary";

  // Resolve bindings, then fire the card action once.
  const handleClick = async (): Promise<void> => {
    if (busy || disabled || typeof eventName !== "string") return;
    const context = resolveContext(action?.event?.context ?? {}, surface.dataModel);
    const safeContext =
      context !== null && typeof context === "object" && !Array.isArray(context)
        ? (context as Record<string, unknown>)
        : {};
    setBusy(true);
    try {
      await onAction({
        name: eventName,
        context: safeContext,
        surface_id: surface.id,
      });
    } catch {
      // The parent surfaces the error; re-enable the control for another try.
    } finally {
      setBusy(false);
    }
  };

  return (
    <button
      type="button"
      className={`a2ui-button a2ui-button--${variant}`}
      onClick={() => {
        void handleClick();
      }}
      disabled={disabled || busy}
      aria-busy={busy}
    >
      {busy ? "Working…" : label}
    </button>
  );
}

interface ChoiceOption {
  id: string;
  title: string;
  subtitle?: string;
  description?: string;
  meta?: string;
  accent?: string;
  art?: string;
}

// Normalise raw choice options into typed option objects.
function readOptions(value: unknown): ChoiceOption[] {
  if (!Array.isArray(value)) return [];
  const options: ChoiceOption[] = [];
  for (const item of value) {
    if (
      item &&
      typeof item === "object" &&
      typeof (item as Record<string, unknown>).id === "string" &&
      typeof (item as Record<string, unknown>).title === "string"
    ) {
      const raw = item as Record<string, unknown>;
      options.push({
        id: raw.id as string,
        title: raw.title as string,
        subtitle: typeof raw.subtitle === "string" ? raw.subtitle : undefined,
        description:
          typeof raw.description === "string" ? raw.description : undefined,
        meta: typeof raw.meta === "string" ? raw.meta : undefined,
        accent: typeof raw.accent === "string" ? raw.accent : undefined,
        art: typeof raw.art === "string" ? raw.art : undefined,
      });
    }
  }
  return options;
}

const ACCENT_VALUES = new Set(["emerald", "amber", "blue", "violet", "rose", "slate"]);
const ART_VALUES = new Set(["river", "ridge", "lake", "peak", "city", "dunes"]);
const ART_FALLBACKS = ["river", "ridge", "lake", "city", "peak", "dunes"];
const ACCENT_FALLBACKS = ["emerald", "amber", "blue", "rose", "violet", "slate"];

// Pick scenery/accent colours from the option text when the model omits them.
function fallbackVisual(
  option: ChoiceOption,
  index: number,
): { art: string; accent: string } {
  const text = `${option.id} ${option.title} ${option.subtitle ?? ""}`.toLowerCase();
  const rules: Array<[RegExp, string, string]> = [
    [/rishikesh|haridwar|river|rafting|ganga/, "river", "emerald"],
    [/mussoorie|shimla|manali|hill|ridge|scenic/, "ridge", "amber"],
    [/nainital|lake|boating|udaipur/, "lake", "blue"],
    [/jaipur|fort|palace|pink city/, "city", "rose"],
    [/agra|taj|mughal/, "city", "amber"],
    [/delhi|mumbai|bengaluru|bangalore|city/, "city", "slate"],
    [/trek|peak|mountain|leh|ladakh|himalaya/, "peak", "violet"],
    [/desert|dune|jaisalmer|bikaner/, "dunes", "amber"],
  ];
  for (const [pattern, art, accent] of rules) {
    if (pattern.test(text)) return { art, accent };
  }
  return {
    art: ART_FALLBACKS[index % ART_FALLBACKS.length],
    accent: ACCENT_FALLBACKS[index % ACCENT_FALLBACKS.length],
  };
}

// Selectable option cards that write back into the data model.
function ChoiceCardsView({
  component,
  dataModel,
  disabled,
  onSelect,
}: {
  component: ComponentDef;
  dataModel: unknown;
  disabled: boolean;
  onSelect: (path: string, value: string) => void;
}): ReactNode {
  const options = readOptions(component.options);
  const valueDef = component.value;
  const binding = isBinding(valueDef) ? valueDef["@path"] : null;
  const resolved = resolveValue(valueDef, dataModel);
  const [localSelected, setLocalSelected] = useState<string>(() =>
    typeof resolved === "string" ? resolved : (options[0]?.id ?? ""),
  );
  useEffect(() => {
    if (typeof resolved === "string" && resolved !== localSelected) {
      setLocalSelected(resolved);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resolved]);
  const selected = typeof resolved === "string" ? resolved : localSelected;
  if (!options.length) return null;

  // Mark an option chosen and sync it into the data model path.
  const select = (id: string): void => {
    if (disabled) return;
    setLocalSelected(id);
    if (binding) onSelect(binding, id);
  };

  return (
    <div className="choice-grid" role="group" aria-label="Options">
      {options.map((option, index) => {
        const isSelected = option.id === selected;
        const fallback = fallbackVisual(option, index);
        const art = option.art && ART_VALUES.has(option.art) ? option.art : fallback.art;
        const accent =
          option.accent && ACCENT_VALUES.has(option.accent) ? option.accent : fallback.accent;
        return (
          <button
            key={option.id}
            type="button"
            aria-pressed={isSelected}
            className={`choice-card${isSelected ? " is-selected" : ""}`}
            onClick={() => select(option.id)}
            disabled={disabled}
          >
            <ChoiceArt art={art} accent={accent} />
            <span className="choice-copy">
              <span className="choice-title">{option.title}</span>
              {option.subtitle && (
                <span className="choice-subtitle">{option.subtitle}</span>
              )}
              {option.description && (
                <span className="choice-description">{option.description}</span>
              )}
              {option.meta && <span className="choice-meta">{option.meta}</span>}
            </span>
            <span className="choice-check" aria-hidden="true">
              {isSelected && <CheckIcon size={13} />}
            </span>
          </button>
        );
      })}
    </div>
  );
}

// Swap a broken card for a safe fallback instead of crashing.
class A2UIErrorBoundary extends Component<
  { children: ReactNode },
  { failed: boolean }
> {
  state = { failed: false };

  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true };
  }

  componentDidCatch(_error: Error, _info: ErrorInfo): void {
    // A malformed card must never break the conversation timeline.
  }

  render(): ReactNode {
    if (this.state.failed) {
      return (
        <div className="a2ui-fallback" role="status">
          This interactive card couldn&rsquo;t be displayed.
        </div>
      );
    }
    return this.props.children;
  }
}

// Hold surface state and render each component tree recursively.
function Surfaces({
  messages,
  onAction,
  disabled,
}: A2UIRendererProps): ReactNode {
  const [surfaces, setSurfaces] = useState<SurfaceState[]>([]);
  const appliedRef = useRef(0);

  useEffect(() => {
    if (messages.length <= appliedRef.current) return;
    const pending = messages.slice(appliedRef.current);
    appliedRef.current = messages.length;
    setSurfaces((previous) => pending.reduce(applyMessage, previous));
  }, [messages]);

  // Write a value into one surface's data model.
  const updateData = (surfaceId: string, path: string, value: unknown): void => {
    setSurfaces((previous) =>
      previous.map((surface) =>
        surface.id === surfaceId
          ? { ...surface, dataModel: setByPath(surface.dataModel, path, value) }
          : surface,
      ),
    );
  };

  // Render one component (and children) by type.
  const renderNode = (
    id: string,
    surface: SurfaceState,
    depth: number,
  ): ReactNode => {
    if (depth > 10) {
      return <div className="a2ui-fallback">Card is nested too deeply.</div>;
    }
    const component = surface.components[id];
    if (!component) return null;
    // Render a child-id list into nodes.
    const children = (key: string): ReactNode[] => {
      const list = component[key];
      if (!Array.isArray(list)) return [];
      return list.map((childId: unknown) =>
        typeof childId === "string" ? (
          <Fragment key={childId}>{renderNode(childId, surface, depth + 1)}</Fragment>
        ) : null,
      );
    };
    switch (component.component) {
      case "Column":
        return (
          <div
            className={`a2ui-column a2ui-gap-${String(component.gap ?? "md")} a2ui-align-${String(component.align ?? "stretch")}`}
          >
            {children("children")}
          </div>
        );
      case "Row":
        return (
          <div
            className={`a2ui-row a2ui-gap-${String(component.gap ?? "sm")} a2ui-align-${String(component.align ?? "center")}${component.wrap ? " a2ui-wrap" : ""}`}
          >
            {children("children")}
          </div>
        );
      case "Card":
        return (
          <section
            className={`a2ui-card a2ui-card--${String(component.tone ?? "plain")}`}
          >
            {typeof component.child === "string"
              ? renderNode(component.child, surface, depth + 1)
              : null}
          </section>
        );
      case "Text": {
        const resolvedText = resolveValue(component.text, surface.dataModel);
        const text =
          resolvedText === null || resolvedText === undefined
            ? ""
            : String(resolvedText);
        const variant =
          typeof component.variant === "string" ? component.variant : "body";
        return <MarkdownText text={text} className={`a2ui-text a2ui-text--${variant}`} />;
      }
      case "Button":
        return (
          <ActionButton
            component={component}
            surface={surface}
            disabled={Boolean(disabled)}
            onAction={onAction}
          />
        );
      case "ChoiceCards":
        return (
          <ChoiceCardsView
            component={component}
            dataModel={surface.dataModel}
            disabled={Boolean(disabled)}
            onSelect={(path, value) => updateData(surface.id, path, value)}
          />
        );
      case "Divider":
        return <hr className="a2ui-divider" />;
      default:
        return (
          <div className="a2ui-fallback">
            This interactive element isn&rsquo;t supported.
          </div>
        );
    }
  };

  if (!surfaces.length) return null;
  return (
    <div className="a2ui-renderer">
      {surfaces.map((surface) =>
        surface.components.root ? (
          <div className="a2ui-surface" key={surface.id} data-surface-id={surface.id}>
            {renderNode("root", surface, 0)}
          </div>
        ) : null,
      )}
    </div>
  );
}

// Public entry: render validated A2UI messages with a safety net.
export function A2UIRenderer(props: A2UIRendererProps): ReactNode {
  return (
    <A2UIErrorBoundary>
      <Surfaces {...props} />
    </A2UIErrorBoundary>
  );
}
