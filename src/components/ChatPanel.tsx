import { type FormEvent, useEffect, useLayoutEffect, useRef, useState } from "react";
import { AnimatePresence, motion, useAnimationControls } from "framer-motion";
import "./ChatPanel.css";

type Activity = { name: string; status: "running" | "finished"; detail: string };
type Message = { id: string; role: "user" | "assistant"; content: string; attachments?: string[]; skill_ids?: string[]; contextLabels?: string[]; activity?: Activity[] };
type Skill = { id: string; name: string; description: string };
type Attachment = { id: string; name: string; mime: string };
type ReasoningEffort = "off" | "low" | "high" | "xhigh";
type ModelState = "unloaded" | "loading" | "loaded" | "unloading" | "error" | "unavailable";
const reasoningOptions: { value: ReasoningEffort; label: string }[] = [
  { value: "off", label: "Off" },
  { value: "low", label: "Low" },
  { value: "high", label: "High" },
  { value: "xhigh", label: "X-High" },
];

function storedReasoningEffort(): ReasoningEffort {
  try {
    const saved = localStorage.getItem("jarvis-reasoning-effort");
    return reasoningOptions.find(option => option.value === saved)?.value ?? "off";
  } catch { return "off"; }
}
type ToolConfirmation = { approval_id: string; path: string; mode: string; content?: string };

const API_URL = "http://127.0.0.1:8008";

async function encodeFile(file: File) {
  const data = await new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] ?? "");
    reader.onerror = () => reject(new Error("Could not read the file."));
    reader.readAsDataURL(file);
  });
  return { name: file.webkitRelativePath || file.name, mime: file.type || "application/octet-stream", data };
}

async function postUpload<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Upload failed.");
  return result as T;
}

export default function ChatPanel({
  visible,
  onConversationStart,
  onSpeechLevel,
}: {
  visible: boolean;
  onConversationStart: () => void;
  onSpeechLevel: (level: number) => void;
}) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [inputHeight, setInputHeight] = useState(44);
  const [pendingMessage, setPendingMessage] = useState<Message | null>(null);
  const [drawBorder, setDrawBorder] = useState(false);
  const [sending, setSending] = useState(false);
  const [sparksVisible, setSparksVisible] = useState(true);
  const [replayActive, setReplayActive] = useState(false);
  const [replayPending, setReplayPending] = useState(false);
  const [thinkingVisible, setThinkingVisible] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const requestRef = useRef<{ id: string; controller: AbortController } | null>(null);
  const [toolConfirmation, setToolConfirmation] = useState<ToolConfirmation | null>(null);
  const [approvalSending, setApprovalSending] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [modelState, setModelState] = useState<ModelState>("unloaded");
  const [inactivityUnloaded, setInactivityUnloaded] = useState(false);
  const loadRequestRef = useRef(false);
  const [reasoningEffort, setReasoningEffort] = useState<ReasoningEffort>(storedReasoningEffort);
  const [reasoningMenuOpen, setReasoningMenuOpen] = useState(false);
  const reasoningMenuRef = useRef<HTMLDivElement>(null);
  const reasoningButtonRef = useRef<HTMLButtonElement>(null);
  const [skills, setSkills] = useState<Skill[]>([]);
  const [selectedSkills, setSelectedSkills] = useState<string[]>([]);
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const imageInput = useRef<HTMLInputElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const skillInput = useRef<HTMLInputElement>(null);
  const folderInput = useRef<HTMLInputElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const addButtonRef = useRef<HTMLButtonElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const messageListRef = useRef<HTMLDivElement>(null);
  const flightRef = useRef<HTMLElement>(null);
  const landingRef = useRef<HTMLElement>(null);
  const [borderSize, setBorderSize] = useState({ width: 0, height: 0 });
  const audioCleanupRef = useRef<() => void>(() => undefined);
  const flightControls = useAnimationControls();

  useEffect(() => {
    const list = messageListRef.current;
    if (list) list.scrollTo({ top: list.scrollHeight, behavior: "instant" as ScrollBehavior });
  }, [messages.length]);

  useEffect(() => {
    if (!visible) return;
    const frame = requestAnimationFrame(() => textareaRef.current?.focus());
    return () => cancelAnimationFrame(frame);
  }, [visible]);

  useLayoutEffect(() => {
    if (!visible || messages.length === 0) {
      setReplayActive(false);
      setReplayPending(false);
      return;
    }
    setReplayActive(false);
    setReplayPending(true);
    const replayTimer = window.setTimeout(() => {
      setReplayPending(false);
      setReplayActive(true);
    }, 820);
    // The composer has just finished revealing; let the first bubbles start
    // rising for a beat before the orb responds to their movement.
    const orbTimer = window.setTimeout(onConversationStart, 920);
    return () => {
      window.clearTimeout(replayTimer);
      window.clearTimeout(orbTimer);
    };
  }, [visible]);

  useEffect(() => {
    if (!visible) {
      setSparksVisible(false);
      return;
    }
    setSparksVisible(true);
    const timer = window.setTimeout(() => setSparksVisible(false), 900);
    return () => window.clearTimeout(timer);
  }, [visible]);

  useEffect(() => () => audioCleanupRef.current(), []);

  useEffect(() => {
    if (!visible) return;
    const controller = new AbortController();
    let lastState: ModelState = "unloaded";
    let transition: number | undefined;
    const refresh = () => {
      void fetch(`${API_URL}/model/status`, { signal: controller.signal })
        .then(response => response.ok ? response.json() : null)
        .then(data => {
          if (!loadRequestRef.current && data && ["unloaded", "loading", "loaded", "unloading", "error", "unavailable"].includes(data.state)) {
            const next = data.state as ModelState;
            if (next === "unloaded" && data.reason === "inactivity" && lastState === "loaded") {
              setModelState("unloading");
              setInactivityUnloaded(true);
              lastState = next;
              transition = window.setTimeout(() => setModelState("unloaded"), 1200);
              return;
            }
            lastState = next;
            setModelState(data.state as ModelState);
            setInactivityUnloaded(data.reason === "inactivity");
          }
        }).catch(() => undefined);
    };
    refresh();
    const timer = window.setInterval(refresh, 2000);
    return () => { controller.abort(); window.clearInterval(timer); window.clearTimeout(transition); };
  }, [visible]);

  async function loadModel() {
    if (loadRequestRef.current || modelState === "loading" || modelState === "loaded" || modelState === "unloading") return;
    loadRequestRef.current = true;
    setInactivityUnloaded(false);
    setModelState("loading");
    try {
      const response = await fetch(`${API_URL}/model/load`, { method: "POST" });
      if (!response.ok) throw new Error("Could not start loading.");
      const data = await response.json() as { state: ModelState };
      setModelState(data.state);
    } catch { setModelState("error"); }
    finally { loadRequestRef.current = false; }
  }

  useEffect(() => {
    if (modelState !== "loaded") setReasoningMenuOpen(false);
  }, [modelState]);

  useEffect(() => {
    const controller = new AbortController();
    void fetch(`${API_URL}/settings/reasoning`, { signal: controller.signal })
      .then(response => response.ok ? response.json() : null)
      .then(settings => {
        try {
          if (localStorage.getItem("jarvis-reasoning-effort")) return;
        } catch { return; }
        const option = reasoningOptions.find(item => item.value === settings?.default);
        if (option) setReasoningEffort(option.value);
      }).catch(() => undefined);
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!reasoningMenuOpen) return;
    reasoningMenuRef.current?.querySelector<HTMLButtonElement>('[aria-checked="true"]')?.focus();
    const close = (event: MouseEvent) => {
      if (!reasoningMenuRef.current?.contains(event.target as Node) && !reasoningButtonRef.current?.contains(event.target as Node)) {
        setReasoningMenuOpen(false);
      }
    };
    const keyboard = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setReasoningMenuOpen(false);
        reasoningButtonRef.current?.focus();
      } else if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
        event.preventDefault();
        const buttons = Array.from(reasoningMenuRef.current?.querySelectorAll<HTMLButtonElement>("button") ?? []);
        const index = buttons.indexOf(document.activeElement as HTMLButtonElement);
        const next = event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1
          : (index + (event.key === "ArrowDown" ? 1 : -1) + buttons.length) % buttons.length;
        buttons[next]?.focus();
      } else if (event.key === "Tab") {
        setReasoningMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", keyboard);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", keyboard);
    };
  }, [reasoningMenuOpen]);

  function selectReasoningEffort(value: ReasoningEffort) {
    setReasoningEffort(value);
    try { localStorage.setItem("jarvis-reasoning-effort", value); } catch { /* Storage may be unavailable. */ }
    setReasoningMenuOpen(false);
    reasoningButtonRef.current?.focus();
  }

  useEffect(() => {
    if (!menuOpen) return;
    menuRef.current?.querySelector<HTMLButtonElement>(".chat-add-menu button")?.focus();
    void fetch(`${API_URL}/skills`).then(async response => {
      if (!response.ok) throw new Error("Could not load skills.");
      setSkills(await response.json() as Skill[]);
    }).catch(() => setUploadError("Could not load local skills."));
    const close = (event: MouseEvent) => {
      if (!menuRef.current?.contains(event.target as Node) && !addButtonRef.current?.contains(event.target as Node)) setMenuOpen(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") { setMenuOpen(false); addButtonRef.current?.focus(); }
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", escape); };
  }, [menuOpen]);

  async function uploadFiles(files: FileList | null, asSkill = false) {
    if (!files?.length) return;
    setUploading(true);
    setUploadError("");
    setMenuOpen(false);
    setReasoningMenuOpen(false);
    try {
      const list = Array.from(files);
      if (list.some(file => file.size > 10 * 1024 * 1024)) throw new Error("Each file must be 10 MB or smaller.");
      if (asSkill) {
        const result = await postUpload<Skill[]>("/skills/import", { files: await Promise.all(list.map(encodeFile)) });
        setSkills(result);
      } else {
        for (const file of list) {
          const encoded = await encodeFile(file);
          const result = await postUpload<Attachment>("/attachments", { ...encoded, name: file.name });
          setAttachments(current => [...current, result]);
        }
      }
    } catch (error) {
      setUploadError(error instanceof Error ? error.message : "Upload failed.");
    } finally { setUploading(false); }
  }

  function resizeTextarea(value: string) {
    const textarea = textareaRef.current;
    if (!textarea) return;
    if (!value) {
      setInputHeight(44);
      textarea.style.overflowY = "hidden";
      setInput(value);
      return;
    }
    const maxHeight = Number.parseFloat(getComputedStyle(textarea).maxHeight);
    const nextHeight = Math.min(Math.max(textarea.scrollHeight, 44), maxHeight);
    setInputHeight(nextHeight);
    textarea.style.overflowY = textarea.scrollHeight > maxHeight ? "auto" : "hidden";
    setInput(value);
  }

  function speak(blob: Blob) {
    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    let context: AudioContext | undefined;
    let frame = 0;
    let source: MediaElementAudioSourceNode | undefined;
    let analyser: AnalyserNode | undefined;

    const cleanup = () => {
      cancelAnimationFrame(frame);
      audio.pause();
      audio.onended = null;
      audio.onerror = null;
      URL.revokeObjectURL(url);
      if (context && context.state !== "closed") void context.close();
      onSpeechLevel(0);
    };
    audioCleanupRef.current();
    audioCleanupRef.current = cleanup;
    audio.onended = cleanup;
    audio.onerror = cleanup;

    try {
      context = new AudioContext();
      analyser = context.createAnalyser();
      analyser.fftSize = 256;
      source = context.createMediaElementSource(audio);
      source.connect(analyser);
      analyser.connect(context.destination);
      void context.resume();
    } catch (error) {
      console.warn("Audio level analysis is unavailable; playing TTS without orb sync.", error);
    }

    void audio.play().then(() => {
      const samples = analyser ? new Uint8Array(analyser.fftSize) : null;
      const readLevel = () => {
        if (!samples || !analyser || audio.paused || audio.ended) return;
        analyser.getByteTimeDomainData(samples);
        let energy = 0;
        for (const sample of samples) {
          const normalized = (sample - 128) / 128;
          energy += normalized * normalized;
        }
        const rms = Math.sqrt(energy / samples.length);
        onSpeechLevel(Math.min(1, Math.max(0, (rms - 0.015) * 3.7)));
        frame = requestAnimationFrame(readLevel);
      };
      readLevel();
    }).catch((error) => {
      console.warn("Jarvis speech playback failed:", error);
      cleanup();
    });
  }

  async function sendMessage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = input.trim() || (attachments.length || selectedSkills.length ? "Use the attached context." : "");
    if (!text || sending || uploading) return;

    const userMessage: Message = { id: crypto.randomUUID(), role: "user", content: text,
      attachments: attachments.map(file => file.id), skill_ids: selectedSkills,
      contextLabels: [...attachments.map(file => file.name), ...selectedSkills.map(id => `Skill: ${skills.find(skill => skill.id === id)?.name ?? id}`)] };
    const editIndex = editingId ? messages.findIndex(message => message.id === editingId) : -1;
    const history = [...(editIndex >= 0 ? messages.slice(0, editIndex) : messages), userMessage];
    setEditingId(null);
    const request = { id: crypto.randomUUID(), controller: new AbortController() };
    requestRef.current = request;
    const assistantMessage: Message = { id: crypto.randomUUID(), role: "assistant", content: "" };
    setPendingMessage(userMessage);
    setMessages([...history, assistantMessage]);
    setThinkingVisible(false);
    resizeTextarea("");
    setAttachments([]);
    setSelectedSkills([]);
    setMenuOpen(false);
    setSending(true);

    try {
      await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
      await flightControls.start({
        opacity: 1,
        y: -16,
        transition: { duration: 0.24, ease: [0.18, 0.72, 0.25, 1] },
      });
      await flightControls.start({
        width: "58%",
        transition: { duration: 0.32, ease: [0.18, 0.72, 0.25, 1] },
      });
      messageListRef.current?.scrollTo({ top: messageListRef.current.scrollHeight, behavior: "instant" as ScrollBehavior });
      await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
      const flightRect = flightRef.current?.getBoundingClientRect();
      const landingRect = landingRef.current?.getBoundingClientRect();
      if (!flightRect || !landingRect) throw new Error("Could not position the sent message.");
      setBorderSize({ width: landingRect.width, height: landingRect.height });
      setDrawBorder(true);
      const landingAnimation = flightControls.start({
        x: landingRect.right - flightRect.right,
        y: landingRect.top - flightRect.top,
        width: landingRect.width,
        transition: { duration: 1.4, ease: [0.22, 1, 0.36, 1] },
      });
      await new Promise<void>((resolve) => window.setTimeout(resolve, 110));
      onConversationStart();
      await landingAnimation;
      setPendingMessage(null);
      setDrawBorder(false);
      setThinkingVisible(true);
      if (request.controller.signal.aborted) return;

      const response = await fetch(`${API_URL}/chat`, {
        method: "POST",
        signal: request.controller.signal,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ request_id: request.id, reasoning_effort: reasoningEffort,
          messages: history.map(({ role, content, attachments, skill_ids }) => ({ role, content, attachments, skill_ids })) }),
      });
      if (!response.ok) throw new Error(`Chat request failed (${response.status})`);
      if (!response.body) throw new Error("The chat service did not return a response stream.");

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let fullResponse = "";
      const appendChunk = (line: string) => {
        if (!line.trim()) return;
        const chunk = JSON.parse(line) as {
          content?: string;
          error?: string;
          confirmation_required?: ToolConfirmation;
          activity?: Activity;
        };
        if (chunk.error) throw new Error(chunk.error);
        if (chunk.confirmation_required) setToolConfirmation(chunk.confirmation_required);
        if (chunk.activity) {
          const activity = chunk.activity;
          setMessages(current => current.map(message => message.id === assistantMessage.id ? {
            ...message, activity: [...(message.activity ?? []).filter(item => !(item.name === activity.name && item.status === "running" && activity.status === "finished")), activity]
          } : message));
        }
        if (chunk.content) {
          fullResponse += chunk.content;
          setMessages((current) => {
            const next = [...current];
            const last = next[next.length - 1];
            if (last?.role === "assistant") {
              next[next.length - 1] = { ...last, content: last.content + chunk.content };
            }
            return next;
          });
        }
      };

      while (true) {
        const { done, value } = await reader.read();
        buffer += decoder.decode(value, { stream: !done });
        const lines = buffer.split("\n");
        buffer = lines.pop() ?? "";
        lines.forEach(appendChunk);
        if (done) break;
      }
      appendChunk(buffer);
      window.dispatchEvent(new Event("spotify-refresh"));

      if (fullResponse.trim()) {
        try {
          const speech = await fetch(`${API_URL}/tts`, {
            method: "POST",
            signal: request.controller.signal,
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ text: fullResponse }),
          });
          if (speech.ok && speech.headers.get("content-type")?.startsWith("audio/")) {
            speak(await speech.blob());
          }
        } catch (error) {
          console.warn("Jarvis TTS request failed:", error);
        }
      }
    } catch (error) {
      if (request.controller.signal.aborted) return;
      const message = error instanceof Error ? error.message : "Unknown error";
      setPendingMessage(null);
      setDrawBorder(false);
      setMessages((current) => {
        if (current[current.length - 1]?.id !== assistantMessage.id) {
          return [...history, { ...assistantMessage, content: `Could not reach Jarvis: ${message}` }];
        }
        const next = [...current];
        const last = next[next.length - 1];
        if (last?.role === "assistant") {
          next[next.length - 1] = { ...last, content: `Could not reach Jarvis: ${message}` };
        }
        return next;
      });
    } finally {
      if (requestRef.current === request) requestRef.current = null;
      setSending(false);
    }
  }

  function stopResponse() {
    const request = requestRef.current;
    if (!request) return;
    if (toolConfirmation) void fetch(`${API_URL}/tool-approval`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ approval_id: toolConfirmation.approval_id, approved: false }) }).catch(() => undefined);
    void fetch(`${API_URL}/chat/stop/${request.id}`, { method: "POST" }).catch(() => undefined);
    request.controller.abort();
    audioCleanupRef.current();
    setToolConfirmation(null);
    setPendingMessage(null);
    setDrawBorder(false);
    setMessages(current => current.map((message, index) => index === current.length - 1 && message.role === "assistant"
      ? { ...message, content: message.content || "Response stopped." } : message));
  }

  function editPrompt(message: Message) {
    if (sending) return;
    setEditingId(message.id);
    resizeTextarea(message.content);
    setAttachments((message.attachments ?? []).map((id, index) => ({ id, name: message.contextLabels?.[index] ?? "Attachment", mime: "" })));
    setSelectedSkills(message.skill_ids ?? []);
    textareaRef.current?.focus();
  }

  async function answerToolConfirmation(approved: boolean) {
    if (!toolConfirmation || approvalSending) return;
    setApprovalSending(true);
    try {
      const response = await fetch(`${API_URL}/tool-approval`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ approval_id: toolConfirmation.approval_id, approved }),
      });
      if (!response.ok) throw new Error(`Confirmation response failed (${response.status})`);
      setToolConfirmation(null);
    } catch (error) {
      console.error("Could not send file change confirmation:", error);
    } finally {
      setApprovalSending(false);
    }
  }

  return (
    <section className={`chat-interface ${visible ? "" : "chat-interface-hidden"}`} aria-label="Jarvis chat">
      <AnimatePresence initial={false}>
        {messages.length > 0 && (
          <motion.div
            className={`chat-transcript ${replayPending ? "chat-transcript-replay-pending" : ""}`}
            initial={false}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 14 }}
            transition={{ duration: 0.35, ease: "easeOut" }}
          >
            <div className="chat-messages" aria-live="polite" ref={messageListRef}>
              {messages.map((message) => (
                <motion.article
                  ref={pendingMessage?.id === message.id ? landingRef : undefined}
                  className={`chat-message chat-message-${message.role} ${pendingMessage?.id === message.id ? "chat-message-landing-hidden" : ""} ${pendingMessage && message.role === "assistant" && !message.content ? "chat-message-assistant-pending" : ""}`}
                  key={message.id}
                  initial={false}
                  animate={replayActive ? { opacity: [0, 1], y: [window.innerHeight * 0.62, 0] } : { opacity: 1, y: 0 }}
                  transition={replayActive
                    ? { opacity: { duration: 0.9, delay: (messages.length - 1 - messages.indexOf(message)) * 0.12 }, y: { duration: 1.5, delay: (messages.length - 1 - messages.indexOf(message)) * 0.12, ease: [0.22, 1, 0.36, 1] } }
                    : { duration: 0.15 }}
                  style={{ width: message.role === "user" ? "58%" : "78%" }}
                >
                  {message.content && (
                    <motion.p
                      initial={{ clipPath: "inset(0 100% 0 0)", opacity: 0 }}
                      animate={{ clipPath: "inset(0 0% 0 0)", opacity: 1 }}
                      transition={{ duration: 0.65, ease: [0.16, 1, 0.3, 1] }}
                    >{message.content}
                      {!!message.contextLabels?.length && <span className="chat-message-context">{message.contextLabels.join(" · ")}</span>}
                    </motion.p>
                  )}
                  {message.role === "user" && <button className="chat-edit" type="button" disabled={sending}
                    onClick={() => editPrompt(message)}>Edit</button>}
                  {message.role === "assistant" && (!!message.activity?.length || (sending && thinkingVisible && !message.content)) && (
                    <details className="chat-activity">
                      <summary>{sending && !message.content ? "Thinking…" : "Activity and sources"}</summary>
                      {(message.activity ?? []).filter(item => item.name !== "Model" || !message.content).map((item, index) => (
                        <div className="chat-activity-item" key={`${item.name}-${index}`}>
                          <strong>{item.name.replace(/_/g, " ")}</strong> <span>{item.status === "running" && !sending ? "Stopped" : item.status}</span>
                          <div>{item.detail.split(/(https?:\/\/[^\s]+)/g).map((part, i) => /^https?:\/\//.test(part)
                            ? <a key={i} href={part} target="_blank" rel="noreferrer">{part}</a> : <span key={i}>{part}</span>)}</div>
                        </div>
                      ))}
                    </details>
                  )}
                </motion.article>
              ))}
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {pendingMessage && (
        <div className="chat-flight-anchor" aria-hidden="true">
          <motion.article
            ref={flightRef}
            className="chat-message chat-message-user chat-flight"
            initial={{ opacity: 0, y: 0, width: "100%" }}
            animate={flightControls}
            style={{ marginLeft: "auto" }}
          >
            <p>{pendingMessage.content}
              {!!pendingMessage.contextLabels?.length && <span className="chat-message-context">{pendingMessage.contextLabels.join(" · ")}</span>}
            </p>
            {drawBorder && (
              <svg className="chat-border-draw" viewBox={`0 0 ${borderSize.width} ${borderSize.height}`} preserveAspectRatio="none" aria-hidden="true">
                <path d={`M 16.5 0.5 H ${borderSize.width - 16.5} Q ${borderSize.width - 0.5} 0.5 ${borderSize.width - 0.5} 16.5 V ${borderSize.height - 5.5} Q ${borderSize.width - 0.5} ${borderSize.height - 0.5} ${borderSize.width - 5.5} ${borderSize.height - 0.5} H 16.5 Q 0.5 ${borderSize.height - 0.5} 0.5 ${borderSize.height - 16.5} V 16.5 Q 0.5 0.5 16.5 0.5 Z`} pathLength="1000" />
              </svg>
            )}
          </motion.article>
        </div>
      )}

      {toolConfirmation && (
        <div className="tool-confirmation-backdrop" role="presentation">
          <section className="tool-confirmation" role="dialog" aria-modal="true" aria-labelledby="tool-confirmation-title">
            <h2 id="tool-confirmation-title">Confirm file or folder change?</h2>
            {toolConfirmation.mode === "delete"
              ? <p>This permanently deletes the target. If it is a folder, all its contents will also be deleted:</p>
              : <p>Jarvis wants to <strong>{toolConfirmation.mode}</strong> in a protected location:</p>}
            <code>{toolConfirmation.path}</code>
            {toolConfirmation.content && <pre className="tool-confirmation-content">{toolConfirmation.content}</pre>}
            <div className="tool-confirmation-actions">
              <button type="button" onClick={() => void answerToolConfirmation(false)} disabled={approvalSending}>Cancel</button>
              <button type="button" onClick={() => void answerToolConfirmation(true)} disabled={approvalSending}>Approve</button>
            </div>
          </section>
        </div>
      )}

      <div className="chat-composer-wrap">
        <div className="chat-model-bar" role="status" aria-live="polite">
          <span>{modelState === "loaded" ? "Model Loaded" : modelState === "loading" ? "Loading model…"
            : modelState === "unloading" ? "Unloading model due to inactivity"
            : inactivityUnloaded ? "Model unloaded due to inactivity. Only tool calls via intent router are available"
            : "Model unloaded. Only tool calls via intent router are available"}</span>
          <button type="button" className="chat-model-load" onClick={() => void loadModel()}
            disabled={modelState === "loading" || modelState === "loaded" || modelState === "unloading"}
            aria-label={modelState === "loaded" ? "Model loaded" : modelState === "loading" ? "Loading model" : modelState === "unloading" ? "Unloading model" : "Load model"}>
            {modelState === "loading" || modelState === "unloading" ? <span className="chat-model-spinner" aria-hidden="true" />
              : modelState === "loaded" ? <span aria-hidden="true">✓</span> : "Load"}
          </button>
        </div>
        {modelState === "error" && <div className="chat-model-error">Could not load the model. Try again.</div>}
        <div className="chat-add-container" ref={menuRef}>
          {menuOpen && <div className="chat-add-menu" aria-label="Add to chat">
            <button type="button" onClick={() => imageInput.current?.click()}>Upload image</button>
            <button type="button" onClick={() => fileInput.current?.click()}>Upload files</button>
            <button type="button" onClick={() => skillInput.current?.click()}>Add skill from SKILL.md</button>
            <button type="button" onClick={() => folderInput.current?.click()}>Add skill folder</button>
            <div className="chat-skill-heading">Local skills</div>
            <div className="chat-skill-list">
              {skills.length === 0 && <span>No local skills found</span>}
              {skills.map(skill => <button type="button" key={skill.id} title={skill.description}
                aria-pressed={selectedSkills.includes(skill.id)} onClick={() => {
                  setSelectedSkills(current => current.includes(skill.id) ? current.filter(id => id !== skill.id) : [...current, skill.id]);
                }}>{selectedSkills.includes(skill.id) ? "✓ " : ""}{skill.name}</button>)}
            </div>
          </div>}
          <input hidden type="file" ref={imageInput} accept="image/png,image/jpeg,image/webp" multiple onChange={event => { void uploadFiles(event.target.files); event.target.value = ""; }} />
          <input hidden type="file" ref={fileInput} multiple onChange={event => { void uploadFiles(event.target.files); event.target.value = ""; }} />
          <input hidden type="file" ref={skillInput} accept=".md" onChange={event => { void uploadFiles(event.target.files, true); event.target.value = ""; }} />
          <input hidden type="file" ref={folderInput} {...{ webkitdirectory: "" }} multiple onChange={event => { void uploadFiles(event.target.files, true); event.target.value = ""; }} />
        </div>
        {(attachments.length > 0 || selectedSkills.length > 0 || uploading || uploadError) && <div className="chat-context-items">
          {attachments.map(file => <button type="button" key={file.id} onClick={() => setAttachments(current => current.filter(item => item.id !== file.id))}>{file.name} ×</button>)}
          {selectedSkills.map(id => <button type="button" key={id} onClick={() => setSelectedSkills(current => current.filter(item => item !== id))}>Skill: {skills.find(skill => skill.id === id)?.name ?? id} ×</button>)}
          {uploading && <span>Uploading…</span>}
          {uploadError && <button type="button" role="alert" onClick={() => setUploadError("")}>{uploadError} ×</button>}
        </div>}
        {editingId && <div className="chat-context-items"><button type="button" onClick={() => {
          setEditingId(null); resizeTextarea(""); setAttachments([]); setSelectedSkills([]);
        }}>Editing prompt · Cancel</button></div>}
        {modelState === "loaded" && reasoningMenuOpen && <div ref={reasoningMenuRef} className="chat-reasoning-menu" role="menu" aria-label="Reasoning effort">
          <div className="chat-reasoning-heading" aria-hidden="true">Reasoning effort</div>
          {reasoningOptions.map(option => <button key={option.value} type="button" role="menuitemradio"
            aria-checked={reasoningEffort === option.value} onClick={() => selectReasoningEffort(option.value)}>
            <span>{option.label}</span>{reasoningEffort === option.value && <span aria-hidden="true">✓</span>}
          </button>)}
        </div>}
        <motion.form
          className="chat-composer"
          onSubmit={sendMessage}
          initial={{ clipPath: "inset(0 100% 0 0)", opacity: 0.35 }}
          animate={visible
            ? { clipPath: "inset(0 0% 0 0)", opacity: 1 }
            : { clipPath: "inset(0 100% 0 0)", opacity: 0 }}
          transition={{ duration: 0.8, ease: [0.16, 1, 0.3, 1] }}
        >
          <button ref={addButtonRef} type="button" className="chat-add-button" aria-label="Add images, files or skills" aria-expanded={menuOpen}
            disabled={sending || uploading} onClick={() => { setReasoningMenuOpen(false); setMenuOpen(open => !open); }}>
            <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><path d="M9 2.5v13M2.5 9h13" /></svg>
          </button>
          <motion.textarea
            ref={textareaRef}
            rows={1}
            animate={{ height: inputHeight }}
            transition={{ height: { duration: 0.22, ease: [0.22, 1, 0.36, 1] } }}
            value={input}
            onChange={(event) => resizeTextarea(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                event.currentTarget.form?.requestSubmit();
              }
            }}
            placeholder="Message Jarvis…"
            aria-label="Message Jarvis"
            disabled={sending}
          />
          {modelState === "loaded" && <div className="chat-reasoning-control">
            <button ref={reasoningButtonRef} type="button" className="chat-reasoning-button"
              aria-label={`Reasoning effort: ${reasoningOptions.find(option => option.value === reasoningEffort)?.label}`}
              aria-haspopup="menu" aria-expanded={reasoningMenuOpen}
              onClick={() => { setMenuOpen(false); setReasoningMenuOpen(open => !open); }}>
              <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M7 14c0-2-3-3.6-3-7a6 6 0 0 1 12 0c0 3.4-3 5-3 7M7 15.5h6M8 18h4" /></svg>
              <span>{reasoningOptions.find(option => option.value === reasoningEffort)?.label}</span>
              <svg className="chat-reasoning-chevron" viewBox="0 0 12 12" aria-hidden="true"><path d="m3 7.5 3-3 3 3" /></svg>
            </button>
          </div>}
          {sending ? <button type="button" onClick={stopResponse} aria-label="Stop response">■</button> :
            <button type="submit" disabled={uploading || (!input.trim() && !attachments.length && !selectedSkills.length)} aria-label="Send message">↑</button>}
        </motion.form>
        {sparksVisible && (
          <div className="chat-sparks" aria-hidden="true">
            {[0, 1, 2, 3].map((spark) => (
              <motion.i
                key={spark}
                initial={{ left: "0%", opacity: 0, scale: 0.3 }}
                animate={{ left: "100%", opacity: [0, 1, 0.8, 0], scale: [0.3, 1.25, 0.7, 0.1] }}
                transition={{ duration: 0.64, delay: spark * 0.075, ease: "easeOut" }}
                style={{ top: `${22 + spark * 16}%` }}
              />
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
