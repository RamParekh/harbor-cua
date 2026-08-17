from __future__ import annotations

import re
from pathlib import Path

from playwright.async_api import Frame, Page, async_playwright

from cua.artifact.schema import ActionRequest, ControlTarget, LocatorKind, LocatorStrategy, Observation

_MAX_ARIA = 12_000


class WebA11ySurface:
    def __init__(self, page: Page) -> None:
        self.page = page

    @classmethod
    async def launch(cls, *, headless: bool = True) -> tuple["WebA11ySurface", object, object]:
        pw = await async_playwright().start()
        browser = await pw.chromium.launch(headless=headless)
        context = await browser.new_context(viewport={"width": 1100, "height": 720})
        page = await context.new_page()
        surface = cls(page)
        surface._pw = pw  # noqa: SLF001
        surface._browser = browser  # noqa: SLF001
        return surface, browser, pw

    async def close(self) -> None:
        browser = getattr(self, "_browser", None)
        pw = getattr(self, "_pw", None)
        if browser:
            await browser.close()
        if pw:
            await pw.stop()

    async def goto(self, url: str) -> None:
        await self.page.goto(url, wait_until="domcontentloaded")
        try:
            await self.page.wait_for_selector("iframe.main", timeout=4000)
            for frame in self.page.frames:
                if frame != self.page.main_frame:
                    await frame.wait_for_load_state("domcontentloaded")
        except Exception:
            pass
        await self.page.wait_for_timeout(200)

    async def current_url(self) -> str:
        return self.page.url

    async def screenshot(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        await self.page.screenshot(path=str(path), full_page=True)

    def _scopes(self) -> list[Page | Frame]:
        scopes: list[Page | Frame] = [self.page]
        for frame in self.page.frames:
            if frame != self.page.main_frame:
                scopes.append(frame)
        return scopes

    async def snapshot(self) -> Observation:
        chunks: list[str] = []
        alerts: list[str] = []
        for i, scope in enumerate(self._scopes()):
            try:
                snap = await scope.locator("body").aria_snapshot()
            except Exception:
                snap = ""
            label = "main" if i == 0 else f"frame:{i}"
            chunks.append(f"[{label}]\n{snap}")
            try:
                text = await scope.inner_text("body")
            except Exception:
                text = ""
            for line in text.splitlines():
                low = line.lower()
                if any(k in low for k in ("error", "denied", "not found", "expired", "notice")):
                    alerts.append(line.strip())
        blob = "\n\n".join(chunks)
        truncated = False
        if len(blob) > _MAX_ARIA:
            blob = blob[:_MAX_ARIA] + "\n…[truncated]"
            truncated = True
        return Observation(
            url=self.page.url,
            title=await self.page.title(),
            aria_snapshot=blob,
            alerts=alerts[:12],
            truncated=truncated,
        )

    async def visible_text(self) -> str:
        parts: list[str] = []
        for scope in self._scopes():
            try:
                parts.append(await scope.inner_text("body"))
            except Exception:
                continue
        return "\n".join(parts)

    async def act(self, action: ActionRequest) -> str | None:
        if action.type.value == "navigate":
            await self.goto(action.url or action.value or "")
            return None
        if action.type.value == "wait":
            await self.page.wait_for_timeout(int(action.value or 300))
            return None
        if action.type.value == "extract":
            if not action.target:
                raise RuntimeError("extract requires a target")
            return await self._extract(action.target)
        locator = await self._resolve(action.target)
        if action.type.value in {"click", "dismiss"}:
            await locator.click(timeout=8000)
        elif action.type.value == "type":
            await locator.fill(action.value or "", timeout=8000)
        elif action.type.value == "select":
            await locator.select_option(action.value or "")
        else:
            raise RuntimeError(f"unsupported action {action.type}")
        await self.page.wait_for_timeout(200)
        return None

    async def wait_for_checkpoint(
        self,
        role: str | None,
        name: str | None,
        text_contains: str | None,
        timeout_ms: int,
    ) -> bool:
        if not role and not name and not text_contains:
            await self.page.wait_for_timeout(min(timeout_ms, 400))
            return True
        deadline_slices = max(1, timeout_ms // 200)
        for _ in range(deadline_slices):
            text = await self.visible_text()
            if text_contains and text_contains.lower() in text.lower():
                return True
            if name and name.lower() in text.lower():
                return True
            if role and name:
                for scope in self._scopes():
                    try:
                        loc = scope.get_by_role(role, name=re.compile(re.escape(name), re.I))
                        if await loc.count():
                            return True
                    except Exception:
                        continue
            await self.page.wait_for_timeout(200)
        return False

    async def _extract(self, target: ControlTarget) -> str:
        loc = await self._resolve(target)
        text = (await loc.inner_text()).strip()
        if not text:
            text = (await loc.get_attribute("value") or "").strip()
        return text

    async def _resolve(self, target: ControlTarget | None):
        if target is None:
            raise RuntimeError("action is missing a target")
        errors: list[str] = []
        for strat in target.strategies:
            try:
                loc = await self._strategy(strat)
                if loc is not None:
                    return loc
            except Exception as exc:
                errors.append(f"{strat.kind}: {exc}")
        raise RuntimeError(f"could not resolve {target.description or target}: {errors}")

    async def _strategy(self, strat: LocatorStrategy):
        if strat.kind == LocatorKind.bbox and strat.x is not None and strat.y is not None:
            # Last-resort; caller should mark fragile.
            await self.page.mouse.click(strat.x, strat.y)
            return self.page.locator("body")
        for scope in self._scopes():
            loc = self._locator_in(scope, strat)
            if loc is None:
                continue
            try:
                if await loc.count():
                    return loc.first
            except Exception:
                continue
        return None

    def _locator_in(self, scope: Page | Frame, strat: LocatorStrategy):
        if strat.kind == LocatorKind.role_name:
            role = strat.role or "generic"
            name = strat.name or ""
            if role in {"none", "generic"} and name:
                labeled = scope.get_by_label(name, exact=strat.exact)
                return labeled
            kwargs = {}
            if name:
                kwargs["name"] = name if strat.exact else re.compile(re.escape(name), re.I)
                kwargs["exact"] = strat.exact
            return scope.get_by_role(role, **kwargs)
        if strat.kind == LocatorKind.text and strat.text:
            return scope.get_by_text(strat.text, exact=False)
        if strat.kind == LocatorKind.css and strat.css:
            return scope.locator(strat.css)
        if strat.kind == LocatorKind.a11y_path and strat.path:
            return scope.locator(strat.path)
        return None
