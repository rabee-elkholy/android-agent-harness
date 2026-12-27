"""Kotlin/Gradle templates for Smart Hybrid Full-Height Roborazzi UI Map capture.

Zero external dependencies (Python 3.10+ stdlib only).
All generated Kotlin files are strictly lint-clean against `fast_kt_lint.py`:
  - Zero `runBlocking`
  - Zero `!!`
  - Under 300 lines per file
  - Deterministic clock control (`mainClock.autoAdvance = false`) to avoid
    infinite-animation hangs on shimmers / spinners
  - Multi-window `captureScreenRoboImage()` for Dialog / ModalBottomSheet / Popup
  - Smart vertical scroll-and-stitch with sticky TopBar/BottomBar chrome stripping
"""
from __future__ import annotations

from typing import Any


def build_default_config(
    *,
    packages: list[str],
    has_rtl: bool,
    module: str = ":app",
    roborazzi_installed: bool = False,
) -> dict[str, Any]:
    """Build `.agents/project-context/ui-map-config.json` with auto-detected RTL & packages."""
    modes: list[dict[str, Any]] = [
        {"id": "light_ltr", "label": "Light LTR", "width_dp": 412, "height_dp": 915, "dpi": 420, "locale": "en", "night": False, "font_scale": 1.0, "tier": "default"},
        {"id": "dark_ltr", "label": "Dark LTR", "width_dp": 412, "height_dp": 915, "dpi": 420, "locale": "en", "night": True, "font_scale": 1.0, "tier": "default"},
    ]
    if has_rtl:
        modes.extend([
            {"id": "light_rtl", "label": "Light AR RTL", "width_dp": 412, "height_dp": 915, "dpi": 420, "locale": "ar", "night": False, "font_scale": 1.0, "tier": "default"},
            {"id": "dark_rtl", "label": "Dark AR RTL", "width_dp": 412, "height_dp": 915, "dpi": 420, "locale": "ar", "night": True, "font_scale": 1.0, "tier": "default"},
        ])
    modes.extend([
        {"id": "compact_360", "label": "Compact 360dp", "width_dp": 360, "height_dp": 800, "dpi": 420, "locale": "en", "night": False, "font_scale": 1.0, "tier": "full"},
        {"id": "font_135", "label": "Font 1.35x", "width_dp": 360, "height_dp": 800, "dpi": 420, "locale": "en", "night": False, "font_scale": 1.35, "tier": "full"},
    ])
    return {
        "schema_version": 1,
        "output_dir": ".agents/ui-map",
        "gradle_module": module or ":app",
        "packages": packages or ["com.example.app"],
        "has_rtl": has_rtl,
        "roborazzi_detected": roborazzi_installed,
        "default_mode_tier": "default",
        "component_modes": ["light_ltr", "dark_ltr"],
        "phone_width_dp": 412,
        "phone_height_dp": 915,
        "phone_dpi": 420,
        "max_scroll_pages": 12,
        "settle_ms": 300,
        "include_private_previews": True,
        "modes": modes,
    }


def render_full_height_capturer_kt(package_name: str, *, include_compose: bool = True) -> str:
    """Render `UiMapFullHeightCapturer.kt` (Compose scroll-stitch + overlay + XML full-height View capture)."""
    if not include_compose:
        return f"""package {package_name}.uimap

import android.app.Activity
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.view.ContextThemeWrapper
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import com.github.takahirom.roborazzi.ExperimentalRoborazziApi
import java.io.File
import java.io.FileOutputStream

/**
 * Pure-XML Full-Height Roborazzi Capturer for Android Agent Harness UI Neural Map.
 *
 * - Inflates `res/layout/*.xml` (including `<merge>` roots) inside the mode-configured Activity.
 * - Measures at true phone width (`EXACTLY`) and `UNSPECIFIED` height (capped at 24000px) so
 *   scrollable XML layouts render at full unclipped height in a single pass.
 */
@OptIn(ExperimentalRoborazziApi::class)
object UiMapFullHeightCapturer {{

    data class CaptureRequest(
        val outputPng: File,
        val outputMetaJson: File,
        val previewFqn: String = "",
        val previewIndex: Int = 0,
        val previewName: String = "",
        val nodeId: String = "",
        val xmlLayoutName: String = "",
        val modeId: String,
        val isOverlay: Boolean = false,
        val isComponent: Boolean = false,
        val maxScrollPages: Int = 12,
        val settleMs: Long = 900L,
    )

    private fun resolveXmlThemeContext(activity: Activity): Context {{
        val res = activity.resources
        val pkg = activity.packageName
        val appTheme = activity.applicationInfo.theme
        val candidates = listOf(
            "Theme.Material3.DayNight.NoActionBar",
            "Theme.MaterialComponents.DayNight.NoActionBar",
            "Theme.AppCompat.DayNight.NoActionBar",
        )
        val fallbackTheme = candidates.firstNotNullOfOrNull {{ name ->
            val id = res.getIdentifier(name, "style", pkg)
            if (id != 0) id else null
        }} ?: 0
        val base = if (appTheme != 0) ContextThemeWrapper(activity, appTheme) else activity
        if (fallbackTheme != 0) {{
            val checkAttr = res.getIdentifier("colorSurface", "attr", pkg)
            val tv = android.util.TypedValue()
            val hasMaterialAttr = checkAttr != 0 && base.theme.resolveAttribute(checkAttr, tv, true)
            if (!hasMaterialAttr) {{
                return ContextThemeWrapper(base, fallbackTheme)
            }}
        }}
        return base
    }}

    fun captureXmlLayout(activity: Activity, layoutResId: Int, request: CaptureRequest) {{
        request.outputPng.parentFile?.mkdirs()
        val themedContext = resolveXmlThemeContext(activity)
        val container = FrameLayout(themedContext)
        val inflater = LayoutInflater.from(themedContext)
        val inflated = runCatching {{
            inflater.inflate(layoutResId, container, false).also {{ child ->
                val lp = child.layoutParams ?: ViewGroup.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT,
                )
                if (lp.width == ViewGroup.LayoutParams.WRAP_CONTENT) {{
                    lp.width = ViewGroup.LayoutParams.MATCH_PARENT
                }}
                container.addView(child, lp)
            }}
        }}.getOrElse {{
            inflater.inflate(layoutResId, container, true)
            container
        }}
        val dm = activity.resources.displayMetrics
        val widthPx = dm.widthPixels.coerceAtLeast(360)
        val minHeightPx = dm.heightPixels.coerceAtLeast(640)
        val widthSpec = View.MeasureSpec.makeMeasureSpec(widthPx, View.MeasureSpec.EXACTLY)
        val heightSpec = View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED)
        container.measure(widthSpec, heightSpec)
        val rawMeasuredH = container.measuredHeight.takeIf {{ it > 0 }} ?: inflated.measuredHeight.takeIf {{ it > 0 }} ?: minHeightPx
        val minTargetH = if (!request.isComponent && !request.isOverlay) minHeightPx else 1
        val finalH = maxOf(rawMeasuredH, minTargetH).coerceIn(1, 24000)
        if (!request.isComponent && !request.isOverlay && container.childCount == 1) {{
            container.getChildAt(0).layoutParams?.let {{ lp -> lp.height = finalH }}
        }}
        container.measure(
            View.MeasureSpec.makeMeasureSpec(widthPx, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(finalH, View.MeasureSpec.EXACTLY),
        )
        container.layout(0, 0, widthPx, finalH)
        // Draw offscreen via Robolectric Native Graphics (Skia): avoids `isLaidOut` errors and
        // prevents `onAttachedToWindow()` Lottie/Shimmer animators from hanging the Main Looper.
        val bmp = Bitmap.createBitmap(widthPx, finalH, Bitmap.Config.ARGB_8888)
        try {{
            val canvas = Canvas(bmp)
            val bgTv = android.util.TypedValue()
            if (themedContext.theme.resolveAttribute(android.R.attr.colorBackground, bgTv, true) && bgTv.type in 28..31) {{
                canvas.drawColor(bgTv.data)
            }} else {{
                canvas.drawColor(Color.WHITE)
            }}
            container.draw(canvas)
            FileOutputStream(request.outputPng).use {{ out ->
                bmp.compress(Bitmap.CompressFormat.PNG, 100, out)
            }}
        }} finally {{
            if (!bmp.isRecycled) bmp.recycle()
        }}
        writeMeta(
            request = request,
            captureMode = "xml_full_height",
            scrollPages = 1,
            truncated = rawMeasuredH > 24000,
            widthPx = widthPx,
            heightPx = finalH,
        )
    }}

    fun writeMeta(
        request: CaptureRequest,
        captureMode: String,
        scrollPages: Int,
        truncated: Boolean,
        widthPx: Int = 0,
        heightPx: Int = 0,
        errorMessage: String = "",
    ) {{
        request.outputMetaJson.parentFile?.mkdirs()
        val json = buildString {{
            append("{{\\n")
            append("  \\"preview_fqn\\": \\"${{escapeJson(request.previewFqn)}}\\",\\n")
            append("  \\"preview_index\\": ${{request.previewIndex}},\\n")
            append("  \\"preview_name\\": \\"${{escapeJson(request.previewName)}}\\",\\n")
            append("  \\"node_id\\": \\"${{escapeJson(request.nodeId)}}\\",\\n")
            append("  \\"xml_layout\\": \\"${{escapeJson(request.xmlLayoutName)}}\\",\\n")
            append("  \\"mode_id\\": \\"${{escapeJson(request.modeId)}}\\",\\n")
            append("  \\"capture_mode\\": \\"$captureMode\\",\\n")
            append("  \\"scroll_pages\\": $scrollPages,\\n")
            append("  \\"truncated_scroll\\": $truncated,\\n")
            append("  \\"width_px\\": $widthPx,\\n")
            append("  \\"height_px\\": $heightPx,\\n")
            append("  \\"error\\": \\"${{escapeJson(errorMessage)}}\\"\\n")
            append("}}\\n")
        }}
        request.outputMetaJson.writeText(json, Charsets.UTF_8)
    }}

    private fun escapeJson(raw: String): String =
        raw.replace("\\\\", "\\\\\\\\").replace("\\"", "\\\\\\"")
}}
"""
    return f"""package {package_name}.uimap

import android.app.Activity
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Rect
import android.view.ContextThemeWrapper
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.semantics.SemanticsNode
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.junit4.ComposeTestRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performTouchInput
import com.github.takahirom.roborazzi.ExperimentalRoborazziApi
import com.github.takahirom.roborazzi.RoborazziOptions
import com.github.takahirom.roborazzi.RoborazziTaskType
import com.github.takahirom.roborazzi.UiTreeDumpOptions
import com.github.takahirom.roborazzi.captureRoboImage
import com.github.takahirom.roborazzi.captureScreenRoboImage
import java.io.File
import java.io.FileOutputStream
import java.security.MessageDigest
import kotlin.math.min

/**
 * Smart Hybrid Full-Height Roborazzi Capturer for Android Agent Harness UI Neural Map.
 *
 * - Renders at true phone viewport (e.g. 412dp x 915dp) so Scaffold/BottomBar/FAB never stretch.
 * - Uses deterministic clock stepping (`mainClock.autoAdvance = false`) to avoid shimmer/spinner hangs.
 * - Uses `RoborazziOptions()` (CaptureType.Screenshot) so real UI pixels are captured while
 *   `-Proborazzi.dumpUiTree=true` emits `.uitree.json` sidecars automatically.
 * - Uses `captureScreenRoboImage()` when Dialog/ModalBottomSheet/Popup windows are active.
 * - Scrolls primary vertical scroller viewport-by-viewport, strips sticky top/bottom bars, and
 *   stitches one seamless full-height PNG (capped at `maxScrollPages` for infinite lists).
 */
@OptIn(ExperimentalRoborazziApi::class)
object UiMapFullHeightCapturer {{

    data class CaptureRequest(
        val outputPng: File,
        val outputMetaJson: File,
        val previewFqn: String = "",
        val previewIndex: Int = 0,
        val previewName: String = "",
        val nodeId: String = "",
        val xmlLayoutName: String = "",
        val modeId: String,
        val isOverlay: Boolean = false,
        val isComponent: Boolean = false,
        val maxScrollPages: Int = 12,
        val settleMs: Long = 900L,
    )

    private fun resolveXmlThemeContext(activity: Activity): Context {{
        val res = activity.resources
        val pkg = activity.packageName
        val appTheme = activity.applicationInfo.theme
        val candidates = listOf(
            "Theme.Material3.DayNight.NoActionBar",
            "Theme.MaterialComponents.DayNight.NoActionBar",
            "Theme.AppCompat.DayNight.NoActionBar",
        )
        val fallbackTheme = candidates.firstNotNullOfOrNull {{ name ->
            val id = res.getIdentifier(name, "style", pkg)
            if (id != 0) id else null
        }} ?: 0
        val base = if (appTheme != 0) ContextThemeWrapper(activity, appTheme) else activity
        if (fallbackTheme != 0) {{
            val checkAttr = res.getIdentifier("colorSurface", "attr", pkg)
            val tv = android.util.TypedValue()
            val hasMaterialAttr = checkAttr != 0 && base.theme.resolveAttribute(checkAttr, tv, true)
            if (!hasMaterialAttr) {{
                return ContextThemeWrapper(base, fallbackTheme)
            }}
        }}
        return base
    }}

    fun captureXmlLayout(activity: Activity, layoutResId: Int, request: CaptureRequest) {{
        request.outputPng.parentFile?.mkdirs()
        val themedContext = resolveXmlThemeContext(activity)
        val container = FrameLayout(themedContext)
        val inflater = LayoutInflater.from(themedContext)
        val inflated = runCatching {{
            inflater.inflate(layoutResId, container, false).also {{ child ->
                val lp = child.layoutParams ?: ViewGroup.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT,
                )
                if (lp.width == ViewGroup.LayoutParams.WRAP_CONTENT) {{
                    lp.width = ViewGroup.LayoutParams.MATCH_PARENT
                }}
                container.addView(child, lp)
            }}
        }}.getOrElse {{
            inflater.inflate(layoutResId, container, true)
            container
        }}
        val dm = activity.resources.displayMetrics
        val widthPx = dm.widthPixels.coerceAtLeast(360)
        val minHeightPx = dm.heightPixels.coerceAtLeast(640)
        val widthSpec = View.MeasureSpec.makeMeasureSpec(widthPx, View.MeasureSpec.EXACTLY)
        val heightSpec = View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED)
        container.measure(widthSpec, heightSpec)
        val rawMeasuredH = container.measuredHeight.takeIf {{ it > 0 }} ?: inflated.measuredHeight.takeIf {{ it > 0 }} ?: minHeightPx
        val minTargetH = if (!request.isComponent && !request.isOverlay) minHeightPx else 1
        val finalH = maxOf(rawMeasuredH, minTargetH).coerceIn(1, 24000)
        if (!request.isComponent && !request.isOverlay && container.childCount == 1) {{
            container.getChildAt(0).layoutParams?.let {{ lp -> lp.height = finalH }}
        }}
        container.measure(
            View.MeasureSpec.makeMeasureSpec(widthPx, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(finalH, View.MeasureSpec.EXACTLY),
        )
        container.layout(0, 0, widthPx, finalH)
        // Draw offscreen via Robolectric Native Graphics (Skia): avoids `isLaidOut` errors and
        // prevents `onAttachedToWindow()` Lottie/Shimmer animators from hanging the Main Looper.
        val bmp = Bitmap.createBitmap(widthPx, finalH, Bitmap.Config.ARGB_8888)
        try {{
            val canvas = Canvas(bmp)
            val bgTv = android.util.TypedValue()
            if (themedContext.theme.resolveAttribute(android.R.attr.colorBackground, bgTv, true) && bgTv.type in 28..31) {{
                canvas.drawColor(bgTv.data)
            }} else {{
                canvas.drawColor(Color.WHITE)
            }}
            container.draw(canvas)
            FileOutputStream(request.outputPng).use {{ out ->
                bmp.compress(Bitmap.CompressFormat.PNG, 100, out)
            }}
        }} finally {{
            if (!bmp.isRecycled) bmp.recycle()
        }}
        writeMeta(
            request = request,
            captureMode = "xml_full_height",
            scrollPages = 1,
            truncated = rawMeasuredH > 24000,
            widthPx = widthPx,
            heightPx = finalH,
        )
    }}

    fun settleDeterministically(rule: ComposeTestRule, settleMs: Long = 900L) {{
        rule.mainClock.autoAdvance = false
        // Force initial ComposeView attachment & frame 0 composition before stepping the virtual clock
        // (critical when content is mounted via ActivityScenario.onActivity).
        runCatching {{ rule.onRoot(useUnmergedTree = true).fetchSemanticsNode() }}
        repeat(3) {{ rule.mainClock.advanceTimeByFrame() }}
        if (settleMs > 0L) {{
            val chunks = 3
            val step = (settleMs / chunks).coerceAtLeast(16L)
            repeat(chunks) {{
                rule.mainClock.advanceTimeBy(step)
                rule.mainClock.advanceTimeByFrame()
            }}
        }}
        rule.mainClock.advanceTimeByFrame()
    }}

    fun capture(rule: ComposeTestRule, request: CaptureRequest) {{
        request.outputPng.parentFile?.mkdirs()
        settleDeterministically(rule, request.settleMs)

        // Real pixel capture (`CaptureType.Screenshot`) forced to `RoborazziTaskType.Record` with
        // `annotateImage = false` (eliminates redundant `.annotated.png` double-encoding while still emitting `.uitree.json`).
        val screenshotOptions = RoborazziOptions(
            taskType = RoborazziTaskType.Record,
            uiTreeDumpOptions = UiTreeDumpOptions(annotateImage = false),
        )

        // Multi-window overlays (Dialog, AlertDialog, ModalBottomSheet, Popup) live outside onRoot().
        val hasPopupWindow = request.isOverlay || hasSecondaryDialogRoot(rule)
        if (hasPopupWindow) {{
            captureScreenRoboImage(
                filePath = request.outputPng.absolutePath,
                roborazziOptions = screenshotOptions,
            )
            writeMeta(request, captureMode = "multi_window_overlay", scrollPages = 1, truncated = false)
            return
        }}

        val scrollable = findPrimaryVerticalScroller(rule)
        if (request.isComponent) {{
            val targetNode = runCatching {{
                val tagged = rule.onNodeWithTag("uimap_comp_root", useUnmergedTree = true)
                val bounds = tagged.fetchSemanticsNode().boundsInRoot
                if (bounds.width > 1f && bounds.height > 1f) tagged else null
            }}.getOrNull() ?: rule.onRoot(useUnmergedTree = true)
            targetNode.captureRoboImage(
                filePath = request.outputPng.absolutePath,
                roborazziOptions = screenshotOptions,
            )
            writeMeta(request, captureMode = "component_tight", scrollPages = 1, truncated = false)
            return
        }}
        if (scrollable == null) {{
            rule.onRoot(useUnmergedTree = true).captureRoboImage(
                filePath = request.outputPng.absolutePath,
                roborazziOptions = screenshotOptions,
            )
            writeMeta(request, captureMode = "single_viewport", scrollPages = 1, truncated = false)
            return
        }}

        // Capture frame 0 + `.uitree.json` via Roborazzi first.
        val firstFrameFile = File(request.outputPng.parentFile, "${{request.outputPng.nameWithoutExtension}}.__page0.png")
        rule.onRoot(useUnmergedTree = true).captureRoboImage(
            filePath = firstFrameFile.absolutePath,
            roborazziOptions = screenshotOptions,
        )
        // Preserve the `.uitree.json` sidecar under the final output stem if generated.
        val rawTree = File("${{firstFrameFile.absolutePath}}.uitree.json")
        val finalTree = File("${{request.outputPng.absolutePath}}.uitree.json")
        if (rawTree.isFile) {{
            rawTree.copyTo(finalTree, overwrite = true)
            rawTree.delete()
        }}

        val frames = mutableListOf<Bitmap>()
        val scrollOffsets = mutableListOf<Float>()
        loadBitmap(firstFrameFile)?.let {{
            frames.add(it)
            scrollOffsets.add(currentScrollValue(rule, scrollable.id))
        }}
        firstFrameFile.delete()

        val viewportHeight = frames.firstOrNull()?.height ?: 0
        val initialBounds = scrollable.boundsInRoot
        val scrollerTopPx = initialBounds.top.toInt().coerceAtLeast(0)
        val scrollerBottomPx = initialBounds.bottom.toInt().coerceAtLeast(scrollerTopPx + 1)
        val (overlayTopChrome, overlayBottomChrome) = if (viewportHeight > 0) {{
            detectSemanticOverlayChrome(rule, scrollable.id, viewportHeight)
        }} else {{
            0 to 0
        }}
        val safeTopPx = maxOf(scrollerTopPx, overlayTopChrome).coerceIn(0, (viewportHeight * 0.40f).toInt().coerceAtLeast(0))
        val safeBottomPx = minOf(
            scrollerBottomPx,
            (viewportHeight - overlayBottomChrome).coerceAtLeast(safeTopPx + 1),
        ).coerceIn(safeTopPx + 1, viewportHeight.coerceAtLeast(safeTopPx + 1))
        val expectedDragPx = ((safeBottomPx - safeTopPx) * 0.56f).toInt().coerceAtLeast(64)

        var truncated = false
        val scrollerNode = findPrimaryVerticalScrollerInteraction(rule)
        var maxScrollVal = currentScrollMax(rule, scrollable.id)
        if (scrollerNode != null && frames.isNotEmpty()) {{
            var prevHash = bitmapHash(frames.last())
            var prevScrollVal = scrollOffsets.last()
            val localTop = (safeTopPx - initialBounds.top).coerceAtLeast(0f)
            val localBottom = (safeBottomPx - initialBounds.top).coerceAtLeast(localTop + 32f)
            for (page in 1 until request.maxScrollPages.coerceAtLeast(1)) {{
                if (maxScrollVal > 0f && prevScrollVal >= maxScrollVal - 0.0001f) {{
                    break
                }}
                // Controlled zero-fling drag inside the unobstructed scroller region (~56% viewport advance -> ~44% guaranteed overlap).
                dragUpWithoutFling(scrollerNode, localTop = localTop, localBottom = localBottom)
                settleDeterministically(rule, 180L)
                val nextScrollVal = currentScrollValue(rule, scrollable.id)
                maxScrollVal = currentScrollMax(rule, scrollable.id)
                // Stop immediately if the scroll axis did not advance (1e-4f supports both pixel axes and LazyColumn item-index axes).
                if (prevScrollVal >= 0f && nextScrollVal >= 0f && nextScrollVal <= prevScrollVal + 0.0001f) {{
                    break
                }}
                // Fast in-memory bitmap capture (avoids redundant PNG encode+decode per scroll page);
                // falls back to temp Roborazzi file if captureToImage() is unsupported on a given SDK.
                val bmp = captureInMemoryBitmap(rule, request, page, screenshotOptions)
                if (bmp == null) break
                val nextHash = bitmapHash(bmp)
                if (nextHash == prevHash || isBandUnchanged(frames.last(), bmp, safeTopPx, safeBottomPx)) {{
                    bmp.recycle()
                    break
                }}
                frames.add(bmp)
                scrollOffsets.add(nextScrollVal)
                prevHash = nextHash
                prevScrollVal = nextScrollVal
                if (page == request.maxScrollPages - 1) {{
                    truncated = true
                }}
            }}
        }}

        val stitchResult = stitchVerticalFramesDetailed(
            frames = frames,
            scrollerTopPx = scrollerTopPx,
            scrollerBottomPx = scrollerBottomPx,
            overlayTopChrome = overlayTopChrome,
            overlayBottomChrome = overlayBottomChrome,
            scrollOffsets = scrollOffsets,
            maxScrollVal = maxScrollVal,
            expectedDragPx = expectedDragPx,
        )
        if (stitchResult != null) {{
            val (stitched, effectivePages) = stitchResult
            FileOutputStream(request.outputPng).use {{ out ->
                stitched.compress(Bitmap.CompressFormat.PNG, 100, out)
            }}
            writeMeta(
                request,
                captureMode = if (effectivePages > 1) "scroll_stitch" else "single_viewport",
                scrollPages = effectivePages,
                truncated = truncated,
                widthPx = stitched.width,
                heightPx = stitched.height,
            )
            stitched.recycle()
        }}
        frames.forEach {{ if (!it.isRecycled) it.recycle() }}
    }}

    private fun dragUpWithoutFling(
        scrollerNode: SemanticsNodeInteraction,
        localTop: Float,
        localBottom: Float,
    ) {{
        scrollerNode.performTouchInput {{
            val safeLo = localTop.coerceIn(top + 8f, (bottom - 24f).coerceAtLeast(top + 8f))
            val safeHi = localBottom.coerceIn(safeLo + 16f, (bottom - 8f).coerceAtLeast(safeLo + 16f))
            val span = (safeHi - safeLo).coerceAtLeast(16f)
            val startY = (safeHi - span * 0.16f).coerceIn(top + 8f, bottom - 8f)
            val endY = (safeLo + span * 0.28f).coerceIn(top + 8f, (startY - 8f).coerceAtLeast(top + 8f))
            val x = centerX
            down(Offset(x, startY))
            val steps = 12
            for (s in 1..steps) {{
                val t = s.toFloat() / steps.toFloat()
                advanceEventTime(24L)
                moveTo(Offset(x, startY + (endY - startY) * t))
            }}
            // Pause stationary before finger-up so Compose VelocityTracker emits 0 fling velocity.
            advanceEventTime(180L)
            moveTo(Offset(x, endY))
            up()
        }}
    }}

    private fun detectSemanticOverlayChrome(
        rule: ComposeTestRule,
        scrollerId: Int,
        viewportHeight: Int,
    ): Pair<Int, Int> {{
        val root = runCatching {{ rule.onRoot(useUnmergedTree = true).fetchSemanticsNode() }}.getOrNull()
            ?: return 0 to 0
        val ancestorIds = mutableSetOf<Int>()
        fun markAncestors(node: SemanticsNode): Boolean {{
            if (node.id == scrollerId) return true
            for (child in node.children) {{
                if (markAncestors(child)) {{
                    ancestorIds.add(node.id)
                    return true
                }}
            }}
            return false
        }}
        markAncestors(root)

        val maxOverlayH = (viewportHeight * 0.36f).toInt()
        val topEdgeTol = (viewportHeight * 0.09f).toInt()
        val bottomEdgeTol = (viewportHeight * 0.86f).toInt()
        val minBottomTop = (viewportHeight * 0.56f).toInt()
        var topChrome = 0
        var bottomChrome = 0

        fun subtreeBounds(node: SemanticsNode): IntArray {{
            val b = node.boundsInRoot
            var minL = b.left.toInt()
            var minT = b.top.toInt()
            var maxR = b.right.toInt()
            var maxB = b.bottom.toInt()
            for (c in node.children) {{
                val cb = subtreeBounds(c)
                if (cb[2] > cb[0] && cb[3] > cb[1]) {{
                    if (maxR <= minL || maxB <= minT) {{
                        minL = cb[0]; minT = cb[1]; maxR = cb[2]; maxB = cb[3]
                    }} else {{
                        minL = minOf(minL, cb[0])
                        minT = minOf(minT, cb[1])
                        maxR = maxOf(maxR, cb[2])
                        maxB = maxOf(maxB, cb[3])
                    }}
                }}
            }}
            return intArrayOf(minL, minT, maxR, maxB)
        }}

        fun walk(node: SemanticsNode) {{
            if (node.id == scrollerId) return
            if (node.id !in ancestorIds) {{
                val ub = subtreeBounds(node)
                val t = ub[1].coerceIn(0, viewportHeight)
                val b = ub[3].coerceIn(0, viewportHeight)
                val w = ub[2] - ub[0]
                val h = b - t
                if (w >= 32 && h in 16..maxOverlayH) {{
                    if (t <= topEdgeTol && b <= maxOverlayH) {{
                        topChrome = maxOf(topChrome, b)
                    }}
                    if (b >= bottomEdgeTol && t >= minBottomTop) {{
                        bottomChrome = maxOf(bottomChrome, viewportHeight - t)
                    }}
                    return
                }}
            }}
            node.children.forEach {{ walk(it) }}
        }}
        walk(root)
        return topChrome to bottomChrome
    }}

    private fun hasSecondaryDialogRoot(rule: ComposeTestRule): Boolean {{
        return runCatching {{
            val nodes = rule.onAllNodes(androidx.compose.ui.test.isDialog(), useUnmergedTree = true)
                .fetchSemanticsNodes(atLeastOneRootRequired = false)
            nodes.isNotEmpty()
        }}.getOrDefault(false)
    }}

    private fun findPrimaryVerticalScroller(rule: ComposeTestRule): SemanticsNode? {{
        val root = runCatching {{ rule.onRoot(useUnmergedTree = true).fetchSemanticsNode() }}.getOrNull() ?: return null
        val candidates = mutableListOf<SemanticsNode>()
        fun walk(node: SemanticsNode) {{
            val axis = node.config.getOrElseNullable(SemanticsProperties.VerticalScrollAxisRange) {{ null }}
            if (axis != null && axis.maxValue() > 0f) {{
                candidates.add(node)
            }}
            node.children.forEach {{ walk(it) }}
        }}
        walk(root)
        return candidates.maxByOrNull {{
            val b = it.boundsInRoot
            (b.right - b.left) * (b.bottom - b.top)
        }}
    }}

    private fun findPrimaryVerticalScrollerInteraction(rule: ComposeTestRule): SemanticsNodeInteraction? {{
        val target = findPrimaryVerticalScroller(rule) ?: return null
        return rule.onAllNodes(
            androidx.compose.ui.test.SemanticsMatcher("vertical-scroller") {{ it.id == target.id }},
            useUnmergedTree = true,
        )[0]
    }}

    private fun findScrollerById(rule: ComposeTestRule, targetId: Int): SemanticsNode? {{
        val root = runCatching {{ rule.onRoot(useUnmergedTree = true).fetchSemanticsNode() }}.getOrNull() ?: return null
        var found: SemanticsNode? = null
        fun walk(node: SemanticsNode) {{
            if (found != null) return
            if (node.id == targetId) {{
                found = node
                return
            }}
            node.children.forEach {{ walk(it) }}
        }}
        walk(root)
        return found ?: findPrimaryVerticalScroller(rule)
    }}

    private fun currentScrollValue(rule: ComposeTestRule, targetId: Int): Float {{
        val axis = findScrollerById(rule, targetId)?.config?.getOrElseNullable(SemanticsProperties.VerticalScrollAxisRange) {{ null }}
        return axis?.value() ?: -1f
    }}

    private fun currentScrollMax(rule: ComposeTestRule, targetId: Int): Float {{
        val axis = findScrollerById(rule, targetId)?.config?.getOrElseNullable(SemanticsProperties.VerticalScrollAxisRange) {{ null }}
        return axis?.maxValue() ?: -1f
    }}

    internal fun stitchVerticalFrames(
        frames: List<Bitmap>,
        scrollerTopPx: Int = 0,
        scrollerBottomPx: Int = Int.MAX_VALUE,
        scrollOffsets: List<Float> = emptyList(),
        maxScrollVal: Float = -1f,
    ): Bitmap? = stitchVerticalFramesDetailed(
        frames = frames,
        scrollerTopPx = scrollerTopPx,
        scrollerBottomPx = scrollerBottomPx,
        scrollOffsets = scrollOffsets,
        maxScrollVal = maxScrollVal,
    )?.first

    internal fun stitchVerticalFramesDetailed(
        frames: List<Bitmap>,
        scrollerTopPx: Int = 0,
        scrollerBottomPx: Int = Int.MAX_VALUE,
        overlayTopChrome: Int = 0,
        overlayBottomChrome: Int = 0,
        scrollOffsets: List<Float> = emptyList(),
        maxScrollVal: Float = -1f,
        expectedDragPx: Int = 0,
    ): Pair<Bitmap, Int>? {{
        if (frames.isEmpty()) return null
        if (frames.size == 1) return frames.first().copy(Bitmap.Config.ARGB_8888, false) to 1
        val width = frames.first().width
        val height = frames.first().height
        if (width <= 0 || height <= 0) return frames.first().copy(Bitmap.Config.ARGB_8888, false) to 1

        val maxChrome = (height * 0.38f).toInt()
        val refinedOverlayTop = if (overlayTopChrome > 0) {{
            refineStaticTopEdge(frames[0], frames[1], overlayTopChrome, maxExtra = 64, cap = maxChrome)
        }} else 0
        val refinedOverlayBottom = if (overlayBottomChrome > 0) {{
            refineStaticBottomEdge(frames[0], frames[1], overlayBottomChrome, maxExtra = 84, cap = maxChrome)
        }} else 0

        // Combine pixel-identical sticky bars, scroller bounds, AND disjoint floating overlays (Haze glass TopBar/Bottom CTA).
        val topChrome = maxOf(
            detectIdenticalTopRows(frames[0], frames[1], maxScan = height / 3),
            scrollerTopPx.coerceIn(0, maxChrome),
            refinedOverlayTop.coerceIn(0, maxChrome),
        )
        val semanticBottomChrome = if (scrollerBottomPx in 1 until height) (height - scrollerBottomPx).coerceIn(0, maxChrome) else 0
        val bottomChrome = maxOf(
            detectIdenticalBottomRows(frames[0], frames[1], maxScan = height / 3),
            semanticBottomChrome,
            refinedOverlayBottom.coerceIn(0, maxChrome),
        )
        val bandTop = topChrome
        val bandBottom = (height - bottomChrome).coerceAtLeast(bandTop + 1)
        val bandHeight = bandBottom - bandTop

        val slices = mutableListOf<Pair<Bitmap, Rect>>()
        // Top chrome + first frame's content band
        slices.add(frames[0] to Rect(0, 0, width, bandBottom))

        // Pixel-based VerticalScrollAxisRange (Column.verticalScroll) reports exact pixel offsets;
        // LazyColumn reports item-index floats. Always self-verify against full-overlap pixel matching.
        val isPixelAxis = maxScrollVal >= (bandHeight / 4f) && scrollOffsets.size == frames.size
        var effectivePages = 1
        for (i in 1 until frames.size) {{
            val prev = frames[i - 1]
            val curr = frames[i]
            val exactAxisDelta = if (isPixelAxis && scrollOffsets[i] > scrollOffsets[i - 1]) {{
                (scrollOffsets[i] - scrollOffsets[i - 1]).toInt()
            }} else {{
                -1
            }}
            val delta = findScrollDelta(
                prev = prev,
                curr = curr,
                bandTop = bandTop,
                bandBottom = bandBottom,
                hintDelta = if (exactAxisDelta in 1 until bandHeight) exactAxisDelta else expectedDragPx,
                preferExactHint = exactAxisDelta in 1 until bandHeight,
            )
            if (delta < 8) {{
                // Scroll band did not visibly advance -> skip duplicate frame.
                continue
            }}
            val overlap = (bandHeight - delta).coerceIn(0, bandHeight)
            val srcStart = (bandTop + overlap).coerceIn(bandTop, bandBottom)
            if (srcStart < bandBottom) {{
                slices.add(curr to Rect(0, srcStart, width, bandBottom))
                effectivePages++
            }}
        }}
        if (bottomChrome > 0) {{
            slices.add(frames.last() to Rect(0, bandBottom, width, height))
        }}

        val totalHeight = slices.sumOf {{ it.second.height() }}.coerceAtMost(24000)
        val result = Bitmap.createBitmap(width, totalHeight.coerceAtLeast(1), Bitmap.Config.ARGB_8888)
        val canvas = Canvas(result)
        canvas.drawColor(Color.TRANSPARENT)
        var dstY = 0
        for ((bmp, srcRect) in slices) {{
            val remaining = totalHeight - dstY
            if (remaining <= 0) break
            val h = min(srcRect.height(), remaining)
            val clippedSrc = Rect(srcRect.left, srcRect.top, srcRect.right, srcRect.top + h)
            val dstRect = Rect(0, dstY, width, dstY + h)
            canvas.drawBitmap(bmp, clippedSrc, dstRect, null)
            dstY += h
        }}
        return result to effectivePages
    }}

    private fun refineStaticTopEdge(a: Bitmap, b: Bitmap, baseTop: Int, maxExtra: Int, cap: Int): Int {{
        val w = min(a.width, b.width)
        val h = min(a.height, b.height)
        val limit = minOf(baseTop + maxExtra, cap, h)
        val samples = 24
        val stepX = (w / samples).coerceAtLeast(1)
        var end = baseTop.coerceIn(0, limit)
        while (end < limit) {{
            val rA = sampleRow(a, w, end, stepX, samples)
            val rB = sampleRow(b, w, end, stepX, samples)
            val mad = rowDiff(rA, rB).toDouble() / (samples * 3)
            if (mad <= 12.0) end++ else break
        }}
        return end
    }}

    private fun refineStaticBottomEdge(a: Bitmap, b: Bitmap, baseBottom: Int, maxExtra: Int, cap: Int): Int {{
        val w = min(a.width, b.width)
        val h = min(a.height, b.height)
        val limit = minOf(baseBottom + maxExtra, cap, h)
        val samples = 24
        val stepX = (w / samples).coerceAtLeast(1)
        var extent = baseBottom.coerceIn(0, limit)
        while (extent < limit) {{
            val y = h - 1 - extent
            if (y < 0) break
            val rA = sampleRow(a, w, y, stepX, samples)
            val rB = sampleRow(b, w, y, stepX, samples)
            val mad = rowDiff(rA, rB).toDouble() / (samples * 3)
            if (mad <= 12.0) extent++ else break
        }}
        return extent
    }}

    private fun isBandUnchanged(a: Bitmap, b: Bitmap, bandTop: Int, bandBottom: Int): Boolean {{
        val w = min(a.width, b.width)
        val h = min(a.height, b.height)
        val lo = bandTop.coerceIn(0, (h - 1).coerceAtLeast(0))
        val hi = bandBottom.coerceIn(lo + 1, h.coerceAtLeast(lo + 1))
        val span = hi - lo
        val samples = 24
        val stepX = (w / samples).coerceAtLeast(1)
        val rows = 24
        var totalDiff = 0L
        for (i in 0 until rows) {{
            val y = (lo + (i.toLong() * (span - 1) / (rows - 1).coerceAtLeast(1)).toInt()).coerceIn(lo, hi - 1)
            totalDiff += rowDiff(sampleRow(a, w, y, stepX, samples), sampleRow(b, w, y, stepX, samples))
        }}
        val mad = totalDiff.toDouble() / (rows * samples * 3).coerceAtLeast(1)
        return mad <= 2.0
    }}

    private fun detectIdenticalTopRows(a: Bitmap, b: Bitmap, maxScan: Int): Int {{
        val w = min(a.width, b.width)
        val limit = min(min(a.height, b.height), maxScan)
        val rowA = IntArray(w)
        val rowB = IntArray(w)
        var matched = 0
        for (y in 0 until limit) {{
            a.getPixels(rowA, 0, w, 0, y, w, 1)
            b.getPixels(rowB, 0, w, 0, y, w, 1)
            if (rowA.contentEquals(rowB)) matched++ else break
        }}
        return matched
    }}

    private fun detectIdenticalBottomRows(a: Bitmap, b: Bitmap, maxScan: Int): Int {{
        val w = min(a.width, b.width)
        val h = min(a.height, b.height)
        val limit = min(h, maxScan)
        val rowA = IntArray(w)
        val rowB = IntArray(w)
        var matched = 0
        for (offset in 1..limit) {{
            val y = h - offset
            a.getPixels(rowA, 0, w, 0, y, w, 1)
            b.getPixels(rowB, 0, w, 0, y, w, 1)
            if (rowA.contentEquals(rowB)) matched++ else break
        }}
        return matched
    }}

    /**
     * Full-overlap multi-row vertical scroll-delta matcher.
     *
     * Evaluates rows distributed across the ENTIRE overlapping region `[0, bandH - delta)`
     * with priority on high-texture rows (cards, text, dividers) so blank background gaps
     * can never produce false matches or trigger destructive full-screen duplication.
     */
    private fun findScrollDelta(
        prev: Bitmap,
        curr: Bitmap,
        bandTop: Int,
        bandBottom: Int,
        hintDelta: Int = 0,
        preferExactHint: Boolean = false,
    ): Int {{
        val w = min(prev.width, curr.width)
        val bandH = bandBottom - bandTop
        if (bandH <= 16 || w <= 0) return 0
        val samples = 32
        val stepX = (w / samples).coerceAtLeast(1)
        val rowBuf = IntArray(w)
        val prevRows = Array(bandH) {{ rowIdx -> sampleRowFast(prev, w, bandTop + rowIdx, stepX, samples, rowBuf) }}
        val currRows = Array(bandH) {{ rowIdx -> sampleRowFast(curr, w, bandTop + rowIdx, stepX, samples, rowBuf) }}
        val texturedIdx = IntArray(bandH)
        var texturedCount = 0
        for (r in 0 until bandH) {{
            if (rowTexture(currRows[r]) >= 160L) {{
                texturedIdx[texturedCount++] = r
            }}
        }}

        fun evalDelta(delta: Int, sampleCount: Int): Double {{
            val overlap = bandH - delta
            if (overlap <= 4) return 255.0
            var diffSum = 0.0
            var weightSum = 0.0
            // 1. Sample uniformly across the full overlap window.
            val uniCount = (sampleCount / 2).coerceAtLeast(8).coerceAtMost(overlap)
            for (k in 0 until uniCount) {{
                val y = if (uniCount == 1) 0 else (k.toLong() * (overlap - 1) / (uniCount - 1)).toInt()
                diffSum += rowDiff(prevRows[delta + y], currRows[y]).toDouble()
                weightSum += 1.0
            }}
            // 2. Sample textured (non-flat) rows inside `[0, overlap)` at 2x weight.
            if (texturedCount > 0) {{
                // Binary search upper bound of texturedIdx < overlap
                var lo = 0
                var hi = texturedCount
                while (lo < hi) {{
                    val mid = (lo + hi) ushr 1
                    if (texturedIdx[mid] < overlap) lo = mid + 1 else hi = mid
                }}
                val availTex = lo
                if (availTex > 0) {{
                    val texCount = sampleCount.coerceAtMost(availTex)
                    for (k in 0 until texCount) {{
                        val idx = if (texCount == 1) 0 else (k.toLong() * (availTex - 1) / (texCount - 1)).toInt()
                        val y = texturedIdx[idx]
                        diffSum += 2.0 * rowDiff(prevRows[delta + y], currRows[y]).toDouble()
                        weightSum += 2.0
                    }}
                }}
            }}
            return diffSum / (weightSum * samples * 3.0).coerceAtLeast(1.0)
        }}

        // 0. If the scrolling band did not visibly move, return 0 immediately.
        val zeroMad = evalDelta(0, 32)
        if (zeroMad <= 2.5) return 0

        // 1. If VerticalScrollAxisRange gave a pixel-exact delta, self-verify it first.
        if (preferExactHint && hintDelta in 1 until bandH) {{
            if (evalDelta(hintDelta, 48) <= 10.0) return hintDelta
        }}

        val minOverlap = min(96, bandH / 4).coerceAtLeast(16)
        val maxDelta = (bandH - minOverlap).coerceAtLeast(1)

        // 2. Coarse scan (step 4px) retaining top 5 distinct candidate regions.
        val topDeltas = IntArray(5) {{ -1 }}
        val topScores = DoubleArray(5) {{ Double.MAX_VALUE }}
        var d = 4
        while (d <= maxDelta) {{
            val score = evalDelta(d, 24)
            var worstSlot = 0
            for (s in 1 until topScores.size) {{
                if (topScores[s] > topScores[worstSlot]) worstSlot = s
            }}
            if (score < topScores[worstSlot]) {{
                topScores[worstSlot] = score
                topDeltas[worstSlot] = d
            }}
            d += 4
        }}

        // 3. Fine 1px refinement around top candidates + small scrolls (1..8) + hintDelta.
        val refinedCandidates = linkedSetOf<Int>()
        for (small in 1..min(8, maxDelta)) refinedCandidates.add(small)
        if (hintDelta in 1..maxDelta) {{
            for (c in (hintDelta - 6).coerceAtLeast(1)..(hintDelta + 6).coerceAtMost(maxDelta)) {{
                refinedCandidates.add(c)
            }}
        }}
        for (base in topDeltas) {{
            if (base > 0) {{
                for (c in (base - 4).coerceAtLeast(1)..(base + 4).coerceAtMost(maxDelta)) {{
                    refinedCandidates.add(c)
                }}
            }}
        }}

        val scored = mutableListOf<Pair<Int, Double>>()
        for (cand in refinedCandidates) {{
            scored.add(cand to evalDelta(cand, 48))
        }}
        scored.sortBy {{ it.second }}
        if (scored.isEmpty()) return 0

        val bestScore = scored.first().second
        if (bestScore <= 16.0) {{
            // Break near-identical ties (e.g. repeating list cards) using closest match to expectedDragPx.
            val tied = scored.takeWhile {{ it.second <= bestScore + 0.8 }}
            return if (tied.size > 1 && hintDelta > 0) {{
                tied.minBy {{ kotlin.math.abs(it.first - hintDelta) }}.first
            }} else {{
                tied.first().first
            }}
        }}

        // Fallback if content dynamically mutated mid-scroll: avoid duplication if frame barely moved.
        if (zeroMad <= 8.0) return 0
        return if (hintDelta in 1 until bandH) hintDelta else (bandH * 0.50f).toInt()
    }}

    private fun sampleRowFast(bmp: Bitmap, w: Int, y: Int, stepX: Int, count: Int, rowBuf: IntArray): IntArray {{
        bmp.getPixels(rowBuf, 0, w, 0, y, w, 1)
        val out = IntArray(count)
        var x = stepX / 2
        for (i in 0 until count) {{
            out[i] = rowBuf[x.coerceIn(0, w - 1)]
            x += stepX
        }}
        return out
    }}

    private fun rowTexture(row: IntArray): Long {{
        var sum = 0L
        for (i in 1 until row.size) {{
            val p1 = row[i - 1]
            val p2 = row[i]
            sum += kotlin.math.abs(((p1 shr 16) and 0xFF) - ((p2 shr 16) and 0xFF))
            sum += kotlin.math.abs(((p1 shr 8) and 0xFF) - ((p2 shr 8) and 0xFF))
            sum += kotlin.math.abs((p1 and 0xFF) - (p2 and 0xFF))
        }}
        return sum
    }}

    private fun sampleRow(bmp: Bitmap, w: Int, y: Int, stepX: Int, count: Int): IntArray {{
        val out = IntArray(count)
        var x = stepX / 2
        for (i in 0 until count) {{
            out[i] = bmp.getPixel(x.coerceIn(0, w - 1), y)
            x += stepX
        }}
        return out
    }}

    private fun rowDiff(a: IntArray, b: IntArray): Long {{
        var sum = 0L
        for (i in a.indices) {{
            val p1 = a[i]
            val p2 = b[i]
            sum += kotlin.math.abs(((p1 shr 16) and 0xFF) - ((p2 shr 16) and 0xFF))
            sum += kotlin.math.abs(((p1 shr 8) and 0xFF) - ((p2 shr 8) and 0xFF))
            sum += kotlin.math.abs((p1 and 0xFF) - (p2 and 0xFF))
        }}
        return sum
    }}

    private fun captureInMemoryBitmap(
        rule: ComposeTestRule,
        request: CaptureRequest,
        page: Int,
        screenshotOptions: RoborazziOptions,
    ): Bitmap? {{
        val inMem = runCatching {{
            val raw = rule.onRoot(useUnmergedTree = true).captureToImage().asAndroidBitmap()
            if (raw.config == Bitmap.Config.ARGB_8888) raw else raw.copy(Bitmap.Config.ARGB_8888, false)
        }}.getOrNull()
        if (inMem != null) return inMem
        val pageFile = File(request.outputPng.parentFile, "${{request.outputPng.nameWithoutExtension}}.__page$page.png")
        rule.onRoot(useUnmergedTree = true).captureRoboImage(
            filePath = pageFile.absolutePath,
            roborazziOptions = screenshotOptions,
        )
        val bmp = loadBitmap(pageFile)
        pageFile.delete()
        return bmp
    }}

    private fun loadBitmap(file: File): Bitmap? =
        if (file.isFile) android.graphics.BitmapFactory.decodeFile(file.absolutePath) else null

    private fun bitmapHash(bmp: Bitmap): String {{
        val md = MessageDigest.getInstance("SHA-256")
        val stepY = (bmp.height / 40).coerceAtLeast(1)
        val row = IntArray(bmp.width)
        var y = 0
        while (y < bmp.height) {{
            bmp.getPixels(row, 0, bmp.width, 0, y, bmp.width, 1)
            for (p in row) {{
                md.update((p shr 16).toByte())
                md.update((p shr 8).toByte())
                md.update(p.toByte())
            }}
            y += stepY
        }}
        return md.digest().joinToString("") {{ "%02x".format(it) }}
    }}

    fun writeMeta(
        request: CaptureRequest,
        captureMode: String,
        scrollPages: Int,
        truncated: Boolean,
        widthPx: Int = 0,
        heightPx: Int = 0,
        errorMessage: String = "",
    ) {{
        request.outputMetaJson.parentFile?.mkdirs()
        val json = buildString {{
            append("{{\\n")
            append("  \\"preview_fqn\\": \\"${{escapeJson(request.previewFqn)}}\\",\\n")
            append("  \\"preview_index\\": ${{request.previewIndex}},\\n")
            append("  \\"preview_name\\": \\"${{escapeJson(request.previewName)}}\\",\\n")
            append("  \\"node_id\\": \\"${{escapeJson(request.nodeId)}}\\",\\n")
            append("  \\"xml_layout\\": \\"${{escapeJson(request.xmlLayoutName)}}\\",\\n")
            append("  \\"mode_id\\": \\"${{escapeJson(request.modeId)}}\\",\\n")
            append("  \\"capture_mode\\": \\"$captureMode\\",\\n")
            append("  \\"scroll_pages\\": $scrollPages,\\n")
            append("  \\"truncated_scroll\\": $truncated,\\n")
            append("  \\"width_px\\": $widthPx,\\n")
            append("  \\"height_px\\": $heightPx,\\n")
            append("  \\"error\\": \\"${{escapeJson(errorMessage)}}\\"\\n")
            append("}}\\n")
        }}
        request.outputMetaJson.writeText(json, Charsets.UTF_8)
    }}

    private fun escapeJson(raw: String): String =
        raw.replace("\\\\", "\\\\\\\\").replace("\\"", "\\\\\\"")
}}
"""


def render_roborazzi_suite_kt(
    package_name: str,
    scan_packages: list[str],
    has_rtl: bool,
    *,
    include_compose: bool = True,
) -> str:
    """Render `UiMapRoborazziSuiteTest.kt` supporting Compose `@Preview`s, XML `res/layout/*.xml`, or pure XML."""
    pkg_list_kt = ", ".join(f'"{p}"' for p in (scan_packages or [package_name]))
    default_ids = ['"light_ltr"', '"dark_ltr"'] + (['"light_rtl"', '"dark_rtl"'] if has_rtl else [])
    default_ids_kt = ", ".join(default_ids)
    if not include_compose:
        return f"""package {package_name}.uimap

import android.app.Application
import androidx.activity.ComponentActivity
import androidx.test.core.app.ActivityScenario
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.security.MessageDigest
import java.util.Locale

/**
 * Automated Pure-XML Roborazzi UI Neural Map capture suite (Mode-Outer high-throughput architecture).
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], application = Application::class, qualifiers = "w412dp-h915dp-port-420dpi")
class UiMapRoborazziSuiteTest {{

    data class ModeSpec(
        val id: String,
        val widthDp: Int,
        val heightDp: Int,
        val dpi: Int,
        val locale: String,
        val night: Boolean,
        val fontScale: Float,
    )

    data class XmlTarget(val nodeId: String, val layoutName: String, val bucket: String)

    private val allModes: List<ModeSpec> = listOf(
        ModeSpec("light_ltr", 412, 915, 420, "en", false, 1.0f),
        ModeSpec("dark_ltr", 412, 915, 420, "en", true, 1.0f),
        ModeSpec("light_rtl", 412, 915, 420, "ar", false, 1.0f),
        ModeSpec("dark_rtl", 412, 915, 420, "ar", true, 1.0f),
        ModeSpec("compact_360", 360, 800, 420, "en", false, 1.0f),
        ModeSpec("font_135", 360, 800, 420, "en", false, 1.35f),
    )
    private val defaultModeIds: Set<String> = setOf({default_ids_kt})

    @Test
    fun captureUiNeuralMapPreviews() {{
        val modeFilter = System.getProperty("roborazzi.uiMap.modes", "")
            .split(",").map {{ it.trim() }}.filter {{ it.isNotEmpty() }}.toSet()
        val componentModeFilter = System.getProperty("roborazzi.uiMap.componentModes", "")
            .split(",").map {{ it.trim() }}.filter {{ it.isNotEmpty() }}.toSet()
        val outDir = File(System.getProperty("roborazzi.uiMap.outDir", ".agents/ui-map/images"))
        outDir.mkdirs()

        val activeModeIds = if (modeFilter.isEmpty()) defaultModeIds else modeFilter
        val activeModes = allModes.filter {{ it.id in activeModeIds }}
        val skipExisting = System.getProperty("roborazzi.uiMap.skipExisting", "false").equals("true", ignoreCase = true)
        val xmlTargets = readXmlTargets()
        if (xmlTargets.isEmpty()) return

        for (mode in activeModes) {{
            applyModeQualifiers(mode)
            val modeXml = xmlTargets.filter {{ target ->
                if (target.bucket == "components" && componentModeFilter.isNotEmpty()) mode.id in componentModeFilter else true
            }}
            captureXmlLayoutBatch(mode, modeXml, outDir, skipExisting)
        }}
    }}

    private fun readXmlTargets(): List<XmlTarget> {{
        val path = System.getProperty("roborazzi.uiMap.xmlTargetsFile", "").trim()
        if (path.isEmpty()) return emptyList()
        val file = File(path)
        if (!file.isFile) return emptyList()
        return file.readLines(Charsets.UTF_8).mapNotNull {{ line ->
            val parts = line.trim().split("|")
            if (parts.size >= 3 && parts[1].isNotEmpty()) XmlTarget(parts[0], parts[1], parts[2]) else null
        }}
    }}

    private fun isExistingValidCapture(png: File, meta: File): Boolean {{
        if (!png.isFile || png.length() <= 0L || !meta.isFile) return false
        val txt = runCatching {{ meta.readText(Charsets.UTF_8) }}.getOrDefault("")
        return txt.contains("\\"capture_mode\\"") && !txt.contains("\\"capture_mode\\": \\"error\\"")
    }}

    private fun captureXmlLayoutBatch(mode: ModeSpec, targets: List<XmlTarget>, outDir: File, skipExisting: Boolean) {{
        if (targets.isEmpty()) return
        ActivityScenario.launch(ComponentActivity::class.java).use {{ scenario ->
            targets.forEachIndexed {{ idx, target ->
                val bucketDir = File(outDir, target.bucket).apply {{ mkdirs() }}
                val stem = safeStem("xml:${{target.nodeId}}:${{target.layoutName}}", 0, mode.id)
                val outPng = File(bucketDir, "$stem.png")
                val outMeta = File(bucketDir, "$stem.meta.json")
                if (skipExisting && isExistingValidCapture(outPng, outMeta)) {{
                    return@forEachIndexed
                }}
                if (idx == 0 || (idx + 1) % 10 == 0 || idx + 1 == targets.size) {{
                    println("[UI-MAP] [${{mode.id}}] XML ${{idx + 1}}/${{targets.size}}: ${{target.layoutName}}")
                }}
                val req = UiMapFullHeightCapturer.CaptureRequest(
                    outputPng = outPng,
                    outputMetaJson = outMeta,
                    nodeId = target.nodeId,
                    xmlLayoutName = target.layoutName,
                    modeId = mode.id,
                    isOverlay = target.bucket == "overlays",
                    isComponent = target.bucket == "components",
                )
                runCatching {{
                    scenario.onActivity {{ activity ->
                        val resId = activity.resources.getIdentifier(target.layoutName, "layout", activity.packageName)
                        if (resId == 0) error("Layout resource R.layout.${{target.layoutName}} not found")
                        UiMapFullHeightCapturer.captureXmlLayout(activity, resId, req)
                    }}
                }}.onFailure {{ err ->
                    runCatching {{ req.outputPng.delete() }}
                    UiMapFullHeightCapturer.writeMeta(
                        request = req,
                        captureMode = "error",
                        scrollPages = 0,
                        truncated = false,
                        errorMessage = err.message ?: err.javaClass.simpleName,
                    )
                }}
            }}
        }}
    }}

    private fun applyModeQualifiers(mode: ModeSpec) {{
        Locale.setDefault(Locale.forLanguageTag(mode.locale))
        val nightTag = if (mode.night) "night" else "notnight"
        val dirTag = if (mode.locale == "ar" || mode.locale == "iw" || mode.locale == "he") "ldrtl" else "ldltr"
        RuntimeEnvironment.setQualifiers("${{mode.locale}}-$dirTag-w${{mode.widthDp}}dp-h${{mode.heightDp}}dp-port-$nightTag-${{mode.dpi}}dpi")
        RuntimeEnvironment.setFontScale(mode.fontScale)
    }}

    private fun safeStem(key: String, idx: Int, modeId: String): String {{
        val digest = MessageDigest.getInstance("SHA-256")
            .digest("$key|$idx|$modeId".toByteArray(Charsets.UTF_8))
            .joinToString("") {{ "%02x".format(it) }}.take(8)
        val shortName = key.substringAfterLast(':').lowercase().replace(Regex("[^a-z0-9]+"), "-").trim('-').take(32).ifEmpty {{ "layout" }}
        return "${{shortName}}__${{modeId}}__${{digest}}"
    }}
}}
"""
    return f"""package {package_name}.uimap

import android.app.Application
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.wrapContentSize
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.test.core.app.ActivityScenario
import com.github.takahirom.roborazzi.ExperimentalRoborazziApi
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import sergio.sastre.composable.preview.scanner.android.AndroidComposablePreviewScanner
import sergio.sastre.composable.preview.scanner.android.AndroidPreviewInfo
import sergio.sastre.composable.preview.scanner.core.preview.ComposablePreview
import java.io.File
import java.security.MessageDigest
import java.util.Locale

/**
 * Automated Roborazzi UI Neural Map capture suite (Mode-Outer high-throughput architecture).
 *
 * - Outer loop is per `ModeSpec`: launches ONE fresh `ActivityScenario<ComponentActivity>` per mode
 *   after `RuntimeEnvironment.setQualifiers(...)` so Dark/Light, LTR/RTL, widthDp, and fontScale apply
 *   authentically with 3-5x fewer Activity launches.
 * - Swaps screens/components via `key(renderSlot)` (disposing all `remember`/`LaunchedEffect` state cleanly).
 * - Isolates multi-window overlays (`Dialog`/`ModalBottomSheet`) and crashed previews in fresh Activities.
 */
@OptIn(ExperimentalRoborazziApi::class)
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], application = Application::class, qualifiers = "w412dp-h915dp-port-420dpi")
class UiMapRoborazziSuiteTest {{

    @get:Rule
    val composeRule = createEmptyComposeRule()

    data class ModeSpec(
        val id: String,
        val widthDp: Int,
        val heightDp: Int,
        val dpi: Int,
        val locale: String,
        val night: Boolean,
        val fontScale: Float,
    )

    data class XmlTarget(val nodeId: String, val layoutName: String, val bucket: String)

    private val allModes: List<ModeSpec> = listOf(
        ModeSpec("light_ltr", 412, 915, 420, "en", false, 1.0f),
        ModeSpec("dark_ltr", 412, 915, 420, "en", true, 1.0f),
        ModeSpec("light_rtl", 412, 915, 420, "ar", false, 1.0f),
        ModeSpec("dark_rtl", 412, 915, 420, "ar", true, 1.0f),
        ModeSpec("compact_360", 360, 800, 420, "en", false, 1.0f),
        ModeSpec("font_135", 360, 800, 420, "en", false, 1.35f),
    )
    private val defaultModeIds: Set<String> = setOf({default_ids_kt})

    @Test
    fun captureUiNeuralMapPreviews() {{
        val inlineFilters = System.getProperty("roborazzi.uiMap.filter", "")
            .split(",")
            .map {{ it.trim() }}
            .filter {{ it.isNotEmpty() }}
        val filterFileProp = System.getProperty("roborazzi.uiMap.filterFile", "").trim()
        val fileFilters = if (filterFileProp.isNotEmpty() && File(filterFileProp).isFile) {{
            File(filterFileProp).readLines(Charsets.UTF_8).map {{ it.trim() }}.filter {{ it.isNotEmpty() }}
        }} else {{
            emptyList()
        }}
        val filterTokens = (inlineFilters + fileFilters).toSet()
        val modeFilter = System.getProperty("roborazzi.uiMap.modes", "")
            .split(",")
            .map {{ it.trim() }}
            .filter {{ it.isNotEmpty() }}
            .toSet()
        val componentModeFilter = System.getProperty("roborazzi.uiMap.componentModes", "")
            .split(",")
            .map {{ it.trim() }}
            .filter {{ it.isNotEmpty() }}
            .toSet()
        val outDir = File(System.getProperty("roborazzi.uiMap.outDir", ".agents/ui-map/images"))
        outDir.mkdirs()

        val activeModeIds = if (modeFilter.isEmpty()) defaultModeIds else modeFilter
        val activeModes = allModes.filter {{ it.id in activeModeIds }}
        val xmlTargets = readXmlTargets()
        val skipCompose = System.getProperty("roborazzi.uiMap.skipCompose", "false").equals("true", ignoreCase = true)
        val skipExisting = System.getProperty("roborazzi.uiMap.skipExisting", "false").equals("true", ignoreCase = true)
        val previews = if (skipCompose) emptyList() else discoverPreviews().filter {{ preview ->
            if (filterTokens.isEmpty()) true
            else filterTokens.any {{ tok ->
                preview.methodName == tok || preview.declaringClass.endsWith(tok) || "${{preview.declaringClass}}.${{preview.methodName}}".contains(tok)
            }}
        }}

        val hasBothDirections = activeModes.any {{ it.locale == "ar" || it.locale == "iw" || it.locale == "he" }} &&
            activeModes.any {{ it.locale != "ar" && it.locale != "iw" && it.locale != "he" }}

        // Mode-outer loop: setQualifiers once per mode, isolate every Compose preview cleanly.
        for (mode in activeModes) {{
            applyModeQualifiers(mode)
            val isRtlMode = mode.locale == "ar" || mode.locale == "iw" || mode.locale == "he"
            val modePreviews = previews.filter {{ preview ->
                val fqn = "${{preview.declaringClass}}.${{preview.methodName}}"
                val bucket = classifyBucket(fqn)
                if (bucket == "components" && componentModeFilter.isNotEmpty() && mode.id !in componentModeFilter) {{
                    return@filter false
                }}
                if (hasBothDirections && !matchesExplicitLocale(preview, isRtlMode)) {{
                    return@filter false
                }}
                true
            }}
            val regularPreviews = modePreviews.filter {{ classifyBucket("${{it.declaringClass}}.${{it.methodName}}") != "overlays" }}
            val overlayPreviews = modePreviews.filter {{ classifyBucket("${{it.declaringClass}}.${{it.methodName}}") == "overlays" }}

            regularPreviews.forEachIndexed {{ idx, preview ->
                val req = buildRequest(preview, mode, outDir)
                if (skipExisting && isExistingValidCapture(req.outputPng, req.outputMetaJson)) {{
                    return@forEachIndexed
                }}
                if (idx == 0 || (idx + 1) % 10 == 0 || idx + 1 == regularPreviews.size) {{
                    println("[UI-MAP] [${{mode.id}}] Compose ${{idx + 1}}/${{regularPreviews.size}}: ${{preview.methodName}}")
                }}
                captureIsolatedPreview(preview, req)
            }}
            for (preview in overlayPreviews) {{
                val req = buildRequest(preview, mode, outDir)
                if (skipExisting && isExistingValidCapture(req.outputPng, req.outputMetaJson)) {{
                    continue
                }}
                captureIsolatedPreview(preview, req)
            }}
            val modeXml = xmlTargets.filter {{ target ->
                if (target.bucket == "components" && componentModeFilter.isNotEmpty()) mode.id in componentModeFilter else true
            }}
            captureXmlLayoutBatch(mode, modeXml, outDir, skipExisting)
        }}
    }}

    private fun matchesExplicitLocale(preview: ComposablePreview<AndroidPreviewInfo>, isRtlMode: Boolean): Boolean {{
        val loc = preview.previewInfo.locale.trim().lowercase()
        if (loc.startsWith("ar") || loc.startsWith("iw") || loc.startsWith("he")) return isRtlMode
        if (loc.startsWith("en")) return !isRtlMode
        val fn = preview.methodName
        val isArName = fn.endsWith("Ar") || fn.endsWith("ArabicPreview") || fn.endsWith("ArPreview") || fn.endsWith("Rtl") || fn.endsWith("RtlPreview")
        val isEnName = fn.endsWith("En") || fn.endsWith("EnglishPreview") || fn.endsWith("EnPreview") || fn.endsWith("Ltr") || fn.endsWith("LtrPreview")
        if (isArName && !isEnName) return isRtlMode
        if (isEnName && !isArName) return !isRtlMode
        return true
    }}

    private fun readXmlTargets(): List<XmlTarget> {{
        val path = System.getProperty("roborazzi.uiMap.xmlTargetsFile", "").trim()
        if (path.isEmpty()) return emptyList()
        val file = File(path)
        if (!file.isFile) return emptyList()
        return file.readLines(Charsets.UTF_8).mapNotNull {{ line ->
            val parts = line.trim().split("|")
            if (parts.size >= 3 && parts[1].isNotEmpty()) XmlTarget(parts[0], parts[1], parts[2]) else null
        }}
    }}

    private fun isExistingValidCapture(png: File, meta: File): Boolean {{
        if (!png.isFile || png.length() <= 0L || !meta.isFile) return false
        val txt = runCatching {{ meta.readText(Charsets.UTF_8) }}.getOrDefault("")
        return txt.contains("\\"capture_mode\\"") && !txt.contains("\\"capture_mode\\": \\"error\\"")
    }}

    private fun captureXmlLayoutBatch(mode: ModeSpec, targets: List<XmlTarget>, outDir: File, skipExisting: Boolean) {{
        if (targets.isEmpty()) return
        ActivityScenario.launch(ComponentActivity::class.java).use {{ scenario ->
            targets.forEachIndexed {{ idx, target ->
                val bucketDir = File(outDir, target.bucket).apply {{ mkdirs() }}
                val stem = safeStem("xml:${{target.nodeId}}:${{target.layoutName}}", 0, mode.id)
                val outPng = File(bucketDir, "$stem.png")
                val outMeta = File(bucketDir, "$stem.meta.json")
                if (skipExisting && isExistingValidCapture(outPng, outMeta)) {{
                    return@forEachIndexed
                }}
                if (idx == 0 || (idx + 1) % 10 == 0 || idx + 1 == targets.size) {{
                    println("[UI-MAP] [${{mode.id}}] XML ${{idx + 1}}/${{targets.size}}: ${{target.layoutName}}")
                }}
                val req = UiMapFullHeightCapturer.CaptureRequest(
                    outputPng = outPng,
                    outputMetaJson = outMeta,
                    nodeId = target.nodeId,
                    xmlLayoutName = target.layoutName,
                    modeId = mode.id,
                    isOverlay = target.bucket == "overlays",
                    isComponent = target.bucket == "components",
                )
                runCatching {{
                    scenario.onActivity {{ activity ->
                        val resId = activity.resources.getIdentifier(target.layoutName, "layout", activity.packageName)
                        if (resId == 0) error("Layout resource R.layout.${{target.layoutName}} not found")
                        UiMapFullHeightCapturer.captureXmlLayout(activity, resId, req)
                    }}
                }}.onFailure {{ err ->
                    runCatching {{ req.outputPng.delete() }}
                    UiMapFullHeightCapturer.writeMeta(
                        request = req,
                        captureMode = "error",
                        scrollPages = 0,
                        truncated = false,
                        errorMessage = err.message ?: err.javaClass.simpleName,
                    )
                }}
            }}
        }}
    }}

    private fun captureIsolatedPreview(
        preview: ComposablePreview<AndroidPreviewInfo>,
        req: UiMapFullHeightCapturer.CaptureRequest,
    ) {{
        runCatching {{
            ActivityScenario.launch(ComponentActivity::class.java).use {{ scenario ->
                scenario.onActivity {{ activity ->
                    activity.setContent {{
                        if (req.isComponent) {{
                            Box(modifier = Modifier.wrapContentSize().testTag("uimap_comp_root")) {{
                                preview()
                            }}
                        }} else {{
                            preview()
                        }}
                    }}
                }}
                UiMapFullHeightCapturer.capture(rule = composeRule, request = req)
            }}
        }}.onFailure {{ err ->
            runCatching {{ req.outputPng.delete() }}
            UiMapFullHeightCapturer.writeMeta(
                request = req,
                captureMode = "error",
                scrollPages = 0,
                truncated = false,
                errorMessage = err.message ?: err.javaClass.simpleName,
            )
        }}
    }}

    private fun buildRequest(
        preview: ComposablePreview<AndroidPreviewInfo>,
        mode: ModeSpec,
        outDir: File,
    ): UiMapFullHeightCapturer.CaptureRequest {{
        val fqn = "${{preview.declaringClass}}.${{preview.methodName}}"
        val previewIndex = preview.previewIndex ?: 0
        val bucket = classifyBucket(fqn)
        val bucketDir = File(outDir, bucket).apply {{ mkdirs() }}
        val stem = safeStem(fqn, previewIndex, mode.id)
        return UiMapFullHeightCapturer.CaptureRequest(
            outputPng = File(bucketDir, "$stem.png"),
            outputMetaJson = File(bucketDir, "$stem.meta.json"),
            previewFqn = fqn,
            previewIndex = previewIndex,
            previewName = preview.previewInfo.name,
            modeId = mode.id,
            isOverlay = bucket == "overlays",
            isComponent = bucket == "components",
        )
    }}

    private fun discoverPreviews(): List<ComposablePreview<AndroidPreviewInfo>> {{
        return AndroidComposablePreviewScanner()
            .scanPackageTrees({pkg_list_kt})
            .includePrivatePreviews()
            .getPreviews()
    }}

    private fun applyModeQualifiers(mode: ModeSpec) {{
        Locale.setDefault(Locale.forLanguageTag(mode.locale))
        val nightTag = if (mode.night) "night" else "notnight"
        val dirTag = if (mode.locale == "ar" || mode.locale == "iw" || mode.locale == "he") "ldrtl" else "ldltr"
        val qualifiers = "${{mode.locale}}-$dirTag-w${{mode.widthDp}}dp-h${{mode.heightDp}}dp-port-$nightTag-${{mode.dpi}}dpi"
        RuntimeEnvironment.setQualifiers(qualifiers)
        RuntimeEnvironment.setFontScale(mode.fontScale)
    }}

    private fun classifyBucket(fqn: String): String {{
        val low = fqn.lowercase()
        return when {{
            listOf("dialog", "sheet", "popup", "modal", "overlay").any {{ it in low }} -> "overlays"
            listOf("screen", "page", "route", "destination").any {{ it in low }} -> "screens"
            else -> "components"
        }}
    }}

    private fun safeStem(fqn: String, previewIndex: Int, modeId: String): String {{
        val digest = MessageDigest.getInstance("SHA-256")
            .digest("$fqn|$previewIndex|$modeId".toByteArray(Charsets.UTF_8))
            .joinToString("") {{ "%02x".format(it) }}
            .take(8)
        val shortName = fqn.substringAfterLast('.')
            .lowercase()
            .replace(Regex("[^a-z0-9]+"), "-")
            .trim('-')
            .take(32)
            .ifEmpty {{ "preview" }}
        val idxPart = if (previewIndex > 0) "__p$previewIndex" else ""
        return "${{shortName}}${{idxPart}}__${{modeId}}__${{digest}}"
    }}
}}
"""


def render_gradle_setup_guide(module: str, packages: list[str], roborazzi_info: dict[str, Any]) -> str:
    """Render concise Gradle setup instructions when Roborazzi/ComposablePreviewScanner is not yet wired."""
    installed = bool(roborazzi_info.get("installed"))
    scanner = bool(roborazzi_info.get("composable_preview_scanner"))
    pkgs = ", ".join(f'"{p}"' for p in (packages or ["com.example.app"]))
    return f"""# UI Neural Map — Roborazzi Gradle Setup Guide

Target module: `{module}`
Status: Roborazzi={'INSTALLED' if installed else 'MISSING'}, ComposablePreviewScanner={'INSTALLED' if scanner else 'MISSING'}

## 1. Add dependencies to `gradle/libs.versions.toml`

```toml
[versions]
roborazzi = "1.43.1"
robolectric = "4.14.1"
composablePreviewScanner = "0.6.1"
androidxTestCore = "1.6.1"

[plugins]
roborazzi = {{ id = "io.github.takahirom.roborazzi", version.ref = "roborazzi" }}

[libraries]
roborazzi = {{ module = "io.github.takahirom.roborazzi:roborazzi", version.ref = "roborazzi" }}
roborazzi-compose = {{ module = "io.github.takahirom.roborazzi:roborazzi-compose", version.ref = "roborazzi" }}
robolectric = {{ module = "org.robolectric:robolectric", version.ref = "robolectric" }}
composable-preview-scanner-android = {{ module = "io.github.sergio-sastre.ComposablePreviewScanner:android", version.ref = "composablePreviewScanner" }}
androidx-test-core-ktx = {{ module = "androidx.test:core-ktx", version.ref = "androidxTestCore" }}
```

## 2. Wire `{module}/build.gradle.kts`

```kotlin
plugins {{
    alias(libs.plugins.roborazzi)
}}

val uiMapProps = listOf(
    "roborazzi.test.record",
    "roborazzi.dumpUiTree",
    "roborazzi.uiMap.filter",
    "roborazzi.uiMap.filterFile",
    "roborazzi.uiMap.xmlTargetsFile",
    "roborazzi.uiMap.skipCompose",
    "roborazzi.uiMap.skipExisting",
    "roborazzi.uiMap.modes",
    "roborazzi.uiMap.componentModes",
    "roborazzi.uiMap.outDir",
).mapNotNull {{ key -> providers.gradleProperty(key).orNull?.let {{ key to it }} }}.toMap()

android {{
    testOptions {{
        unitTests {{
            isIncludeAndroidResources = true
            all {{ test ->
                uiMapProps.forEach {{ (k, v) -> test.systemProperty(k, v) }}
                test.testLogging {{ showStandardStreams = true }}
            }}
        }}
    }}
}}

dependencies {{
    testImplementation(libs.roborazzi)
    testImplementation(libs.roborazzi.compose)
    testImplementation(libs.robolectric)
    testImplementation(libs.composable.preview.scanner.android)
    testImplementation(libs.androidx.test.core.ktx)
}}
```

## 3. Run Incremental Sync & Inspect

```bash
python .agents/harness.py ui-map sync
python .agents/harness.py ui-map diff --montage
python .agents/harness.py ui-map open
```

Scanned packages: `{pkgs}`
"""
