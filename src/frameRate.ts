const FRAME_INTERVAL_MS = 1000 / 60;

const nativeRequestAnimationFrame = window.requestAnimationFrame.bind(window);
const nativeCancelAnimationFrame = window.cancelAnimationFrame.bind(window);
const pendingCallbacks = new Map<number, FrameRequestCallback>();

let callbackId = 0;
let scheduledFrame: number | null = null;
let scheduledTimeout: number | null = null;
let lastDispatchTime = 0;

function scheduleFrame() {
  if (scheduledFrame !== null || scheduledTimeout !== null || pendingCallbacks.size === 0) return;

  scheduledFrame = nativeRequestAnimationFrame((timestamp) => {
    scheduledFrame = null;
    const delay = FRAME_INTERVAL_MS - (timestamp - lastDispatchTime);
    if (lastDispatchTime !== 0 && delay > 0) {
      scheduledTimeout = window.setTimeout(() => {
        scheduledTimeout = null;
        scheduleFrame();
      }, delay);
      return;
    }

    lastDispatchTime = timestamp;
    const callbacksForFrame = [...pendingCallbacks.keys()];
    for (const id of callbacksForFrame) {
      const callback = pendingCallbacks.get(id);
      if (!callback) continue;
      pendingCallbacks.delete(id);
      callback(timestamp);
    }
    scheduleFrame();
  });
}

window.requestAnimationFrame = (callback) => {
  const id = ++callbackId;
  pendingCallbacks.set(id, callback);
  scheduleFrame();
  return id;
};

window.cancelAnimationFrame = (id) => {
  pendingCallbacks.delete(id);
  if (pendingCallbacks.size !== 0) return;
  if (scheduledFrame !== null) {
    nativeCancelAnimationFrame(scheduledFrame);
    scheduledFrame = null;
  }
  if (scheduledTimeout !== null) {
    window.clearTimeout(scheduledTimeout);
    scheduledTimeout = null;
  }
};
