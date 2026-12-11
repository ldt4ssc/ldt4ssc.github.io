// External links leave the project website's frameset: they open in the top window.
// One delegated listener, so it also covers pages loaded by Material's instant navigation.
document.addEventListener("click", event => {
  const link = event.target.closest("a[href]");
  if (!link || link.closest(".md-search-result__item")) return;
  const url = link.href;

  // If it's an external link
  if (!url.includes(window.location.host)) {
    event.preventDefault();
    try {
      window.top.location.href = url;
    } catch (e) {
      window.location.href = url;
    }
  }
});
