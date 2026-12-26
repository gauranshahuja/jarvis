// Hand tracking on its own thread, so that the 3D screen stays smooth while a
// frame is being looked at. holo.html sends pictures; this answers with one
// list of 21 points per hand.
import { FilesetResolver, HandLandmarker } from "/vendor/tasks-vision/vision_bundle.mjs";

// a full address: the library may itself have come from the CDN
const VENDOR = self.location.origin + "/vendor/";
let tracker = null;

async function start(delegate) {
  const files = await FilesetResolver.forVisionTasks(VENDOR + "tasks-vision/wasm", true);
  tracker = await HandLandmarker.createFromOptions(files, {
    baseOptions: { modelAssetPath: VENDOR + "hand_landmarker.task", delegate },
    runningMode: "VIDEO", numHands: 2,
  });
  // the first look is slow (it prepares the model): do it before saying "ready"
  tracker.detectForVideo(new ImageData(320, 240), performance.now());
}

onmessage = async ({ data }) => {
  try {
    if (data.start) {
      await start(data.start);
      postMessage({ ready: true });
    } else if (data.picture) {
      const began = performance.now();
      const { landmarks } = tracker.detectForVideo(data.picture, began);
      data.picture.close();
      postMessage({ hands: landmarks, ms: performance.now() - began });
    }
  } catch (e) {
    postMessage({ error: String(e?.message || e) });
  }
};
