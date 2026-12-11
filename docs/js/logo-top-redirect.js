// The logo leads to the project home, in the top window (escapes the project website's frameset).
// Delegated and in the capture phase, so it runs before Material's instant navigation.
document.addEventListener("click", event => {
  // Material for MkDocs logo element
  const logo = event.target.closest(".md-header__button.md-logo, .md-logo");
  if (!logo) return;
  event.preventDefault();
  event.stopPropagation();

  const targetUrl = "https://ldt4ssc.eu/";

  try {
    // Try to navigate the top-level window (escapes the frameset)
    window.top.location = targetUrl;
  } catch (e) {
    // Fallback: at least navigate the current frame
    window.location = targetUrl;
  }
}, true);
