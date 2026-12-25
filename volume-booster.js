// @description User Volume up to 1000% for Discord Phoenix on Windows x64
// @version 1.2.0
// @platform windows-x86_64
// @permissions native

// Compatible with the settings of Shamil's Volume Booster 1.1.1.
const HASH = "__DLL_HASH__";
const URL_DLL = "__DLL_URL__";
let lib = null, stopped = false, reason = "Loading…";

function tell(text) {
  phoenix.log.info("[volume-booster]", text);
  phoenix.ui.toast("Volume Booster · " + text);
}
function nativeCall(name, arg) {
  return phoenix.native.call(lib, name, arg || "");
}
function errorText(e) {
  const raw = String(e);
  const m = /sunbird_native_init returned (-\d+)/.exec(raw);
  if (!m) return raw;
  if (m[1] === "-3") return "Discord build unknown or function changed. Boost disabled.";
  if (m[1] === "-9") return "Incompatible audio engine. Boost disabled.";
  if (m[1] === "-1") return "Unsupported Sunbird native API.";
  return "Could not attach a volume handler (" + m[1] + "). Boost disabled.";
}
function syncConfig() {
  if (lib === null) return;
  const n = Number(settings.multiplier);
  const mult = Number.isFinite(n) ? Math.min(5, Math.max(1, Math.round(n * 2) / 2)) : 5;
  try {
    nativeCall("vb_set_config", (settings.enabled ? "1," : "0,") + mult);
  } catch (e) { tell(errorText(e)); }
}
const settings = phoenix.settings.define({
  enabled: {
    type: "switch", title: "Enable Volume Booster", default: true,
    description: "After disabling, reconnect to voice to remove any active boost.",
    onChange: syncConfig,
  },
  multiplier: {
    type: "slider", title: "Maximum volume (200% × multiplier)",
    default: 5, min: 1, max: 5, step: 0.5,
    description: "Start at low volume. Reopen the user menu after changing this limit.",
    onChange: syncConfig,
  },
  showStatus: {
    type: "button", title: "Check hook status",
    onPress() {
      try { tell(lib === null ? reason : nativeCall("vb_status")); }
      catch (e) { tell(errorText(e)); }
    },
  },
  clearSaved: {
    type: "button", title: "Reset saved boosts (reconnect to voice afterwards)",
    onPress() {
      if (lib === null) return tell(reason);
      try { tell(nativeCall("vb_clear_boosts") === "ok" ? "Boosts cleared." : "Storage error."); }
      catch (e) { tell(errorText(e)); }
    },
  },
});
phoenix.onUnload(() => { stopped = true; lib = null; });
(async () => {
  if (!phoenix.native) {
    reason = "Waiting for native permission.";
    return;
  }
  try {
    const id = await phoenix.native.load(URL_DLL, HASH);
    if (stopped) return;
    lib = id;
    syncConfig();
    // Discord can defer loading the in-process audio engine until voice starts.
    while (!stopped) {
      const status = nativeCall("vb_status") || "";
      if (!status.includes("media=0")) {
        phoenix.log.info("[volume-booster]", status);
        if (status.includes("media=-")) tell("Incompatible audio engine. Boost disabled.");
        break;
      }
      await phoenix.sleep(2000);
    }
  } catch (e) {
    if (stopped) return;
    reason = errorText(e);
    phoenix.log.error("[volume-booster]", String(e));
    if (!String(e).includes("hasn't allowed")) tell(reason);
  }
})();
