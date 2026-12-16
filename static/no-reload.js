const target = (button) => button?.getAttribute("formaction") || button?.form?.getAttribute("action");

let queue = Promise.resolve();
let leaving = false;

addEventListener("beforeunload", () => { leaving = true; });
document.addEventListener("click", (event) => {
  const control = event.target.closest("[data-dismiss-cancel]");
  if (!control) return;
  event.preventDefault();
  const confirmation = control.closest("details");
  confirmation.open = false;
  confirmation.querySelector("summary").focus();
});
document.addEventListener("submit", (event) => {
  const url = target(event.submitter);
  if (!event.target.matches("[data-no-reload]") || !url) {
    leaving = true;
    return;
  }
  event.preventDefault();
  queue = queue.then(() => update(url, { method: "POST" }, true))
    .catch(() => leaving || location.reload());
});

async function update(url, options, showMessages = false) {
  if (leaving) return;
  const response = await fetch(url, options);
  if (!response.ok) throw new Error(`Request failed (${response.status})`);
  if (leaving) return;
  const page = new DOMParser().parseFromString(await response.text(), "text/html");
  if (leaving) return;

  const content = document.querySelector("#content");
  const top = content.getBoundingClientRect().top;
  const active = document.activeElement;
  const focusedAction = target(active);
  const focusedLink = active?.getAttribute("href");
  const parts = showMessages ? ["#main-nav", "#messages", "#content"] : ["#main-nav", "#content"];

  for (const selector of parts) {
    const current = document.querySelector(selector);
    const updated = page.querySelector(selector);
    if (updated && current.innerHTML !== updated.innerHTML) {
      current.replaceChildren(...updated.childNodes);
    }
  }

  if (!active?.isConnected) {
    const controls = [...document.querySelectorAll("button:not(:disabled), a[href]")];
    controls.find((control) => (focusedAction && target(control) === focusedAction)
      || (focusedLink && control.getAttribute("href") === focusedLink))?.focus({ preventScroll: true });
  }
  if (top < 0) scrollBy(0, content.getBoundingClientRect().top - top);
  if (showMessages) document.querySelector(".flash-error")?.scrollIntoView({ block: "nearest" });
}

async function refresh() {
  if (!document.hidden && !leaving) {
    const url = new URL(location.href);
    url.searchParams.delete("added");
    const options = { cache: "no-store", headers: { "X-Live-Refresh": "1" } };
    queue = queue.then(() => update(url, options)).catch(() => {});
    await queue;
  }
  setTimeout(refresh, 1000);
}

if (document.querySelector("[data-live]")) setTimeout(refresh, 1000);
addEventListener("pageshow", () => { leaving = false; });
