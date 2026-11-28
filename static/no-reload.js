const PARTS = ["nav", "#messages", "#content"];

const target = (button) => button.getAttribute("formaction") || button.form?.getAttribute("action");

let queue = Promise.resolve();

let leaving = false;
addEventListener("beforeunload", () => { leaving = true; });
document.addEventListener("click", (event) => { if (event.target.closest("a")) leaving = true; });

document.addEventListener("submit", (event) => {
  const button = event.submitter;
  leaving = !button || !event.target.matches("[data-no-reload]");
  if (leaving) return;
  event.preventDefault();
  queue = queue.then(() => update(target(button))).catch(() => leaving || location.reload());
});

async function update(url) {
  const response = await fetch(url, { method: "POST" });
  const page = new DOMParser().parseFromString(await response.text(), "text/html");

  const content = document.querySelector("#content");
  const top = content.getBoundingClientRect().top;
  const focused = target(document.activeElement);

  for (const part of PARTS) {
    document.querySelector(part).replaceChildren(...page.querySelector(part).childNodes);
  }

  const buttons = [...document.querySelectorAll("[data-no-reload] button")];
  buttons.find((button) => target(button) === focused)?.focus({ preventScroll: true });
  if (top < 0) scrollBy(0, content.getBoundingClientRect().top - top);
  document.querySelector(".flash-error")?.scrollIntoView({ block: "nearest" });
}
