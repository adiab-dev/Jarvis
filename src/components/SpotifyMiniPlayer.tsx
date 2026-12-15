import { useCallback, useEffect, useRef, useState } from "react";

const API_URL = "http://127.0.0.1:8008";
const TRACK_TRANSITION_GRACE_MS = 2000;
const COMMAND_SETTLE_MS = 1200;
type SpotifyStatus = {
  open: boolean;
  track: string;
  playing: boolean | null;
  isPaused: boolean;
  songTimeStamp: number;
  lengthRemaining: number | null;
  image: string | null;
};

export default function SpotifyMiniPlayer() {
  const [status, setStatus] = useState<SpotifyStatus | null>(null);
  const [error, setError] = useState("");
  const refreshTimer = useRef<number | null>(null);

  const refresh = useCallback(async () => {
    try {
      const response = await fetch(`${API_URL}/spotify/status`);
      if (!response.ok) return;
      const next = await response.json() as SpotifyStatus;
      setStatus(next);
      if (refreshTimer.current !== null) window.clearTimeout(refreshTimer.current);
      refreshTimer.current = null;
      if (!next.isPaused && next.lengthRemaining !== null && Number.isFinite(next.lengthRemaining)) {
        refreshTimer.current = window.setTimeout(
          () => void refresh(),
          Math.max(1000, next.lengthRemaining * 1000 + TRACK_TRANSITION_GRACE_MS),
        );
      }
    } catch { /* the local backend may still be starting */ }
  }, []);

  useEffect(() => {
    void refresh();
    const handlePlaybackCommand = () => {
      window.setTimeout(() => void refresh(), COMMAND_SETTLE_MS);
    };
    window.addEventListener("spotify-refresh", handlePlaybackCommand);
    return () => {
      window.removeEventListener("spotify-refresh", handlePlaybackCommand);
      if (refreshTimer.current !== null) window.clearTimeout(refreshTimer.current);
    };
  }, [refresh]);

  async function command(action: string) {
    setError("");
    try {
      const response = await fetch(`${API_URL}/spotify/control`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action }),
      });
      const result = await response.json() as { message?: string };
      if (!response.ok) throw new Error(result.message ?? "Spotify control failed.");
      if (result.message?.startsWith("Couldn't") || result.message?.startsWith("Could not") || result.message?.includes("couldn't")) {
        setError(result.message);
      }
      await new Promise((resolve) => window.setTimeout(resolve, COMMAND_SETTLE_MS));
      await refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Spotify control failed.");
    }
  }

  if (!status?.open) return null;
  return (
    <aside className="spotify-mini-player" aria-label="Spotify controls">
      {status.image ? <img className="spotify-mini-art" src={status.image} alt="Album artwork" /> :
        <div className="spotify-mini-art spotify-mini-art-empty" aria-label="Album artwork unavailable"><span>♫</span></div>}
      <div className="spotify-mini-track" title={status.track}>{status.track || "Spotify is open"}</div>
      <div className="spotify-mini-controls">
        <button type="button" aria-label="Previous track" title="Previous" onClick={() => void command("previous")}>⏮</button>
        <button type="button" aria-label="Play or pause" title="Play / pause" onClick={() => void command("toggle")}>⏯</button>
        <button type="button" aria-label="Next track" title="Next" onClick={() => void command("next")}>⏭</button>
      </div>
      {error && <span className="spotify-mini-error" role="status">{error}</span>}
    </aside>
  );
}
