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


def render_full_height_capturer_kt(package_name: str) -> str:
    """Render `UiMapFullHeightCapturer.kt` (Smart Hybrid scroll-stitch + multi-window overlay capture)."""
    return f"""package {package_name}.uimap

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Rect
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.semantics.SemanticsNode
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.junit4.ComposeTestRule
import androidx.compose.ui.test.onAllNodes
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeUp
import com.github.takahirom.roborazzi.ExperimentalRoborazziApi
import com.github.takahirom.roborazzi.RoborazziOptions
import com.github.takahirom.roborazzi.RoborazziTaskType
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
        val previewFqn: String,
        val previewIndex: Int = 0,
        val previewName: String = "",
        val modeId: String,
        val isOverlay: Boolean,
        val isComponent: Boolean,
        val maxScrollPages: Int = 12,
        val settleMs: Long = 300L,
    )

    fun settleDeterministically(rule: ComposeTestRule, settleMs: Long = 300L) {{
        rule.mainClock.autoAdvance = false
        rule.mainClock.advanceTimeByFrame()
        if (settleMs > 0L) {{
            rule.mainClock.advanceTimeBy(settleMs)
        }}
        rule.mainClock.advanceTimeByFrame()
    }}

    fun capture(rule: ComposeTestRule, request: CaptureRequest) {{
        request.outputPng.parentFile?.mkdirs()
        settleDeterministically(rule, request.settleMs)

        // Real pixel capture (`CaptureType.Screenshot`) forced to `RoborazziTaskType.Record` so running
        // standard `testDebugUnitTest` always writes PNGs + `.uitree.json` (with `-Proborazzi.dumpUiTree=true`).
        val screenshotOptions = RoborazziOptions(taskType = RoborazziTaskType.Record)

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
        if (scrollable == null || request.isComponent) {{
            rule.onRoot(useUnmergedTree = true).captureRoboImage(
                filePath = request.outputPng.absolutePath,
                roborazziOptions = screenshotOptions,
            )
            writeMeta(request, captureMode = if (request.isComponent) "component_tight" else "single_viewport", scrollPages = 1, truncated = false)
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
        loadBitmap(firstFrameFile)?.let {{ frames.add(it) }}
        firstFrameFile.delete()

        var truncated = false
        val scrollerNode = findPrimaryVerticalScrollerInteraction(rule)
        if (scrollerNode != null && frames.isNotEmpty()) {{
            var prevHash = bitmapHash(frames.last())
            for (page in 1 until request.maxScrollPages.coerceAtLeast(1)) {{
                // TouchInjectionScope coordinates are local to the scrollable node (0..height), not root coordinates.
                scrollerNode.performTouchInput {{
                    swipeUp(
                        startY = bottom * 0.85f,
                        endY = (bottom * 0.15f).coerceAtLeast(top + 8f),
                        durationMillis = 250L,
                    )
                }}
                settleDeterministically(rule, 150L)
                // Fast in-memory bitmap capture (avoids redundant PNG encode+decode per scroll page);
                // falls back to temp Roborazzi file if captureToImage() is unsupported on a given SDK.
                val bmp = captureInMemoryBitmap(rule, request, page, screenshotOptions)
                if (bmp == null) break
                val nextHash = bitmapHash(bmp)
                if (nextHash == prevHash) {{
                    bmp.recycle()
                    break
                }}
                frames.add(bmp)
                prevHash = nextHash
                if (page == request.maxScrollPages - 1) {{
                    truncated = true
                }}
            }}
        }}

        val stitched = stitchVerticalFrames(frames)
        if (stitched != null) {{
            FileOutputStream(request.outputPng).use {{ out ->
                stitched.compress(Bitmap.CompressFormat.PNG, 100, out)
            }}
            writeMeta(
                request,
                captureMode = if (frames.size > 1) "scroll_stitch" else "single_viewport",
                scrollPages = frames.size,
                truncated = truncated,
                widthPx = stitched.width,
                heightPx = stitched.height,
            )
            stitched.recycle()
        }}
        frames.forEach {{ if (!it.isRecycled) it.recycle() }}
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

    internal fun stitchVerticalFrames(frames: List<Bitmap>): Bitmap? {{
        if (frames.isEmpty()) return null
        if (frames.size == 1) return frames.first().copy(Bitmap.Config.ARGB_8888, false)
        val width = frames.first().width
        val height = frames.first().height
        if (width <= 0 || height <= 0) return frames.first().copy(Bitmap.Config.ARGB_8888, false)

        // Detect identical sticky top & bottom chrome rows across frame 0 and frame 1.
        val topChrome = detectIdenticalTopRows(frames[0], frames[1], maxScan = height / 3)
        val bottomChrome = detectIdenticalBottomRows(frames[0], frames[1], maxScan = height / 3)
        val bandTop = topChrome
        val bandBottom = (height - bottomChrome).coerceAtLeast(bandTop + 1)
        val bandHeight = bandBottom - bandTop

        val slices = mutableListOf<Pair<Bitmap, Rect>>()
        // Top chrome + first frame's content band
        slices.add(frames[0] to Rect(0, 0, width, bandBottom))

        for (i in 1 until frames.size) {{
            val prev = frames[i - 1]
            val curr = frames[i]
            val overlap = findBandOverlap(prev, curr, bandTop, bandBottom)
            val srcStart = (bandTop + overlap).coerceIn(bandTop, bandBottom)
            if (srcStart < bandBottom) {{
                slices.add(curr to Rect(0, srcStart, width, bandBottom))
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
        return result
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

    private fun findBandOverlap(prev: Bitmap, curr: Bitmap, bandTop: Int, bandBottom: Int): Int {{
        val w = min(prev.width, curr.width)
        val bandH = bandBottom - bandTop
        val stripH = min(24, bandH / 4).coerceAtLeast(4)
        val prevHashes = LongArray(bandH) {{ rowHash(prev, w, bandTop + it) }}
        val currHashes = LongArray(bandH) {{ rowHash(curr, w, bandTop + it) }}
        for (overlap in (bandH - stripH) downTo stripH) {{
            var match = true
            val prevStart = bandH - overlap
            for (k in 0 until stripH) {{
                if (prevHashes[prevStart + k] != currHashes[k]) {{
                    match = false
                    break
                }}
            }}
            if (match) return overlap
        }}
        // Clean delta fallback (~20% overlap when gradient/parallax prevents exact row equality)
        return (bandH * 0.20f).toInt()
    }}

    private fun rowHash(bmp: Bitmap, w: Int, y: Int): Long {{
        var h = 1125899906842597L
        val step = (w / 32).coerceAtLeast(1)
        var x = 0
        while (x < w) {{
            h = 31L * h + bmp.getPixel(x, y).toLong()
            x += step
        }}
        return h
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


def render_roborazzi_suite_kt(package_name: str, scan_packages: list[str], has_rtl: bool) -> str:
    """Render `UiMapRoborazziSuiteTest.kt` using Mode-Outer Activity reuse (3-5x faster) + overlay/crash isolation."""
    pkg_list_kt = ", ".join(f'"{p}"' for p in (scan_packages or [package_name]))
    default_ids = ['"light_ltr"', '"dark_ltr"'] + (['"light_rtl"', '"dark_rtl"'] if has_rtl else [])
    default_ids_kt = ", ".join(default_ids)
    return f"""package {package_name}.uimap

import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.runtime.Composable
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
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
@Config(sdk = [34], qualifiers = "w412dp-h915dp-port-420dpi")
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
        val previews = discoverPreviews().filter {{ preview ->
            if (filterTokens.isEmpty()) true
            else filterTokens.any {{ tok ->
                preview.methodName == tok || preview.declaringClass.endsWith(tok) || "${{preview.declaringClass}}.${{preview.methodName}}".contains(tok)
            }}
        }}

        // Mode-outer loop: 1 Activity launch per mode for all screens/components (3-5x faster).
        for (mode in activeModes) {{
            applyModeQualifiers(mode)
            val modePreviews = previews.filter {{ preview ->
                val bucket = classifyBucket("${{preview.declaringClass}}.${{preview.methodName}}")
                if (bucket == "components" && componentModeFilter.isNotEmpty()) mode.id in componentModeFilter else true
            }}
            val regularPreviews = modePreviews.filter {{ classifyBucket("${{it.declaringClass}}.${{it.methodName}}") != "overlays" }}
            val overlayPreviews = modePreviews.filter {{ classifyBucket("${{it.declaringClass}}.${{it.methodName}}") == "overlays" }}

            captureSharedActivityBatch(mode, regularPreviews, outDir)
            for (preview in overlayPreviews) {{
                captureIsolatedPreview(mode, preview, outDir)
            }}
        }}
    }}

    private fun captureSharedActivityBatch(
        mode: ModeSpec,
        previews: List<ComposablePreview<AndroidPreviewInfo>>,
        outDir: File,
    ) {{
        if (previews.isEmpty()) return
        val activeContent = mutableStateOf<(@Composable () -> Unit)?>(null)
        val renderSlot = mutableIntStateOf(0)
        var scenario: ActivityScenario<ComponentActivity>? = null

        fun ensureScenario(): ActivityScenario<ComponentActivity> {{
            val current = scenario
            if (current != null) return current
            val fresh = ActivityScenario.launch(ComponentActivity::class.java)
            fresh.onActivity {{ activity ->
                activity.setContent {{
                    val slot = renderSlot.intValue
                    val content = activeContent.value
                    key(slot) {{
                        content?.invoke()
                    }}
                }}
            }}
            scenario = fresh
            return fresh
        }}

        try {{
            for (preview in previews) {{
                val req = buildRequest(preview, mode, outDir)
                runCatching {{
                    val active = ensureScenario()
                    active.onActivity {{
                        activeContent.value = {{ preview() }}
                        renderSlot.intValue += 1
                    }}
                    UiMapFullHeightCapturer.capture(rule = composeRule, request = req)
                    active.onActivity {{
                        activeContent.value = null
                        renderSlot.intValue += 1
                    }}
                    composeRule.mainClock.advanceTimeByFrame()
                }}.onFailure {{ err ->
                    UiMapFullHeightCapturer.writeMeta(
                        request = req,
                        captureMode = "error",
                        scrollPages = 0,
                        truncated = false,
                        errorMessage = err.message ?: err.javaClass.simpleName,
                    )
                    runCatching {{ scenario?.close() }}
                    scenario = null
                    activeContent.value = null
                }}
            }}
        }} finally {{
            runCatching {{ scenario?.close() }}
        }}
    }}

    private fun captureIsolatedPreview(
        mode: ModeSpec,
        preview: ComposablePreview<AndroidPreviewInfo>,
        outDir: File,
    ) {{
        val req = buildRequest(preview, mode, outDir)
        runCatching {{
            ActivityScenario.launch(ComponentActivity::class.java).use {{ scenario ->
                scenario.onActivity {{ activity ->
                    activity.setContent {{ preview() }}
                }}
                UiMapFullHeightCapturer.capture(rule = composeRule, request = req)
            }}
        }}.onFailure {{ err ->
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

[plugins]
roborazzi = {{ id = "io.github.takahirom.roborazzi", version.ref = "roborazzi" }}

[libraries]
roborazzi = {{ module = "io.github.takahirom.roborazzi:roborazzi", version.ref = "roborazzi" }}
roborazzi-compose = {{ module = "io.github.takahirom.roborazzi:roborazzi-compose", version.ref = "roborazzi" }}
robolectric = {{ module = "org.robolectric:robolectric", version.ref = "robolectric" }}
composable-preview-scanner-android = {{ module = "io.github.sergio-sastre.ComposablePreviewScanner:android", version.ref = "composablePreviewScanner" }}
```

## 2. Wire `{module}/build.gradle.kts`

```kotlin
plugins {{
    alias(libs.plugins.roborazzi)
}}

android {{
    testOptions {{
        unitTests {{
            isIncludeAndroidResources = true
            all {{ test ->
                listOf(
                    "roborazzi.test.record",
                    "roborazzi.dumpUiTree",
                    "roborazzi.uiMap.filter",
                    "roborazzi.uiMap.filterFile",
                    "roborazzi.uiMap.modes",
                    "roborazzi.uiMap.componentModes",
                    "roborazzi.uiMap.outDir",
                ).forEach {{ key ->
                    project.findProperty(key)?.toString()?.let {{ test.systemProperty(key, it) }}
                }}
                test.outputs.upToDateWhen {{ !project.hasProperty("roborazzi.uiMap.outDir") }}
            }}
        }}
    }}
}}

dependencies {{
    testImplementation(libs.roborazzi)
    testImplementation(libs.roborazzi.compose)
    testImplementation(libs.robolectric)
    testImplementation(libs.composable.preview.scanner.android)
    testImplementation("androidx.test:core-ktx:1.6.1")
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
