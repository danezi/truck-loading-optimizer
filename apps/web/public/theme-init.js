// Sets the dark theme class before the first paint, so dark users never see a light flash.
// It mirrors PreferenceEffects in src/app/AppProviders.tsx, which takes over once React runs.
// A plain file, not an inline script, so a strict Content-Security-Policy needs no hash.
(function () {
  var theme = "system";
  try {
    var stored = JSON.parse(window.localStorage.getItem("tlo.preferences") || "null");
    if (stored && stored.state && typeof stored.state.theme === "string") {
      theme = stored.state.theme;
    }
  } catch (error) {
    // Storage blocked or corrupt: the device setting decides, React re-applies the store later.
    void error;
  }
  var dark =
    theme === "dark" ||
    (theme !== "light" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.classList.toggle("dark", dark);
})();
