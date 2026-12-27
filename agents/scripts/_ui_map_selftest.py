"""Deterministic selftest suite for the Roborazzi Full-Height Screen & Neural UI Map (`ui-map`)."""
from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _png_montage import write_png_rgb  # noqa: E402
import fast_kt_lint  # noqa: E402
import pre_tool_safety as pts  # noqa: E402
import session_start_context as ssc  # noqa: E402
import ui_map  # noqa: E402


def _make_png(path: Path, width: int, height: int, rgb: tuple[int, int, int]) -> None:
    buf = bytearray(bytes(rgb) * (width * height))
    write_png_rgb(path, width, height, buf)


def _create_android_fixture(repo: Path) -> None:
    (repo / "settings.gradle.kts").write_text('include(":app", ":core:designsystem")\n', encoding="utf-8")
    (repo / "gradlew").write_text("#!/bin/sh\n", encoding="utf-8")
    (repo / "app" / "build.gradle.kts").parent.mkdir(parents=True, exist_ok=True)
    (repo / "app" / "build.gradle.kts").write_text(
        'plugins { id("com.android.application") }\n',
        encoding="utf-8",
    )
    (repo / "app" / "src" / "main" / "res" / "values-ar").mkdir(parents=True, exist_ok=True)
    (repo / "app" / "src" / "main" / "res" / "values-ar" / "strings.xml").write_text(
        '<resources><string name="home_title">الرئيسية</string></resources>\n',
        encoding="utf-8",
    )

    # Shared Design System button + theme
    ds_dir = repo / "core" / "designsystem" / "src" / "main" / "kotlin" / "com" / "demo" / "ds"
    ds_dir.mkdir(parents=True, exist_ok=True)
    (ds_dir / "AppTheme.kt").write_text(
        "package com.demo.ds\nimport androidx.compose.runtime.Composable\n"
        "@Composable fun AppTheme(content: @Composable () -> Unit) { content() }\n",
        encoding="utf-8",
    )
    (ds_dir / "BrandPrimaryButton.kt").write_text(
        "package com.demo.ds\nimport androidx.compose.runtime.Composable\nimport androidx.compose.ui.tooling.preview.Preview\n"
        "@Composable fun BrandPrimaryButton(label: String, onClick: () -> Unit) {}\n"
        "@Preview @Composable private fun BrandPrimaryButtonPreview() { BrandPrimaryButton(\"Go\") {} }\n",
        encoding="utf-8",
    )

    # Feature UI: HomeScreen (with UiState, Dialog, inline ModalBottomSheet, BrandPrimaryButton, Previews)
    ui_dir = repo / "app" / "src" / "main" / "kotlin" / "com" / "demo" / "app" / "ui"
    ui_dir.mkdir(parents=True, exist_ok=True)
    (ui_dir / "HomeUiState.kt").write_text(
        "package com.demo.app.ui\n"
        "sealed interface HomeUiState {\n"
        "    data object Loading : HomeUiState\n"
        "    data class Content(val items: List<String>, val showDelete: Boolean = false) : HomeUiState\n"
        "    data class Error(val message: String) : HomeUiState\n"
        "}\n",
        encoding="utf-8",
    )
    (ui_dir / "DeleteConfirmDialog.kt").write_text(
        "package com.demo.app.ui\nimport androidx.compose.runtime.Composable\nimport androidx.compose.ui.tooling.preview.Preview\n"
        "@Composable fun DeleteConfirmDialog(onConfirm: () -> Unit, onDismiss: () -> Unit) {}\n"
        "@Preview @Composable private fun DeleteConfirmDialogPreview() { DeleteConfirmDialog({}, {}) }\n",
        encoding="utf-8",
    )
    (ui_dir / "HomeScreen.kt").write_text(
        "package com.demo.app.ui\n"
        "import androidx.compose.runtime.Composable\n"
        "import androidx.compose.ui.tooling.preview.Preview\n"
        "import com.demo.ds.BrandPrimaryButton\n"
        "@Composable fun HomeScreen(state: HomeUiState, onOpenDetail: () -> Unit, onOpenSettings: () -> Unit) {\n"
        "    BrandPrimaryButton(label = \"Next\", onClick = onOpenDetail)\n"
        "    if (state is HomeUiState.Content && state.showDelete) {\n"
        "        DeleteConfirmDialog(onConfirm = {}, onDismiss = {})\n"
        "    }\n"
        "    if (showFilterSheet) {\n"
        "        ModalBottomSheet(onDismissRequest = {}) {}\n"
        "    }\n"
        "}\n"
        "@Preview(name = \"Content\") @Composable private fun HomeScreenContentPreview() {\n"
        "    HomeScreen(HomeUiState.Content(listOf(\"A\")), {}, {})\n"
        "}\n"
        "@Preview(name = \"Loading\") @Composable private fun HomeScreenLoadingPreview() {\n"
        "    HomeScreen(HomeUiState.Loading, {}, {})\n"
        "}\n",
        encoding="utf-8",
    )
    (ui_dir / "DetailScreen.kt").write_text(
        "package com.demo.app.ui\nimport androidx.compose.runtime.Composable\nimport androidx.compose.ui.tooling.preview.Preview\n"
        "@Composable fun DetailScreen(id: String) { val safe = \"</script><!--xss-->\" }\n"
        "@Preview @Composable private fun DetailScreenPreview() { DetailScreen(\"1\") }\n",
        encoding="utf-8",
    )
    # SettingsScreen has NO @Preview to verify MISSING_PREVIEW coverage gap detection
    (ui_dir / "SettingsScreen.kt").write_text(
        "package com.demo.app.ui\nimport androidx.compose.runtime.Composable\n"
        "@Composable fun SettingsScreen() {}\n",
        encoding="utf-8",
    )
    # ProfileScreen delegates to stateless ProfileScreenContent (real-world Hilt/MVI pattern)
    # AND uses parentheses inside @Preview(name = "Profile (Dark)")!
    (ui_dir / "ProfileScreen.kt").write_text(
        "package com.demo.app.ui\n"
        "import androidx.compose.runtime.Composable\n"
        "import androidx.compose.ui.tooling.preview.Preview\n"
        "import com.demo.ds.BrandPrimaryButton\n"
        "@Composable fun ProfileScreen(viewModel: ProfileViewModel) {\n"
        "    ProfileScreenContent(name = \"User\")\n"
        "}\n"
        "@Composable fun ProfileScreenContent(name: String) {\n"
        "    BrandPrimaryButton(label = name, onClick = {})\n"
        "}\n"
        "@Preview(name = \"Profile (Dark)\")\n"
        "@Composable private fun ProfileScreenContentDarkPreview() {\n"
        "    ProfileScreenContent(name = \"User\")\n"
        "}\n",
        encoding="utf-8",
    )
    (ui_dir / "AppNavHost.kt").write_text(
        "package com.demo.app.ui\nimport androidx.compose.runtime.Composable\n"
        "object HomeRoute\nobject DetailRoute\nobject SettingsRoute\n"
        "@Composable fun AppNavHost(navController: NavController) {\n"
        "    NavHost(navController = navController, startDestination = HomeRoute) {\n"
        "        composable<HomeRoute> {\n"
        "            HomeScreen(\n"
        "                state = HomeUiState.Loading,\n"
        "                onOpenDetail = { navController.navigate(DetailRoute) },\n"
        "                onOpenSettings = { navController.navigate(SettingsRoute) },\n"
        "            )\n"
        "        }\n"
        "        composable<DetailRoute> { DetailScreen(id = \"1\") }\n"
        "        composable<SettingsRoute> { SettingsScreen() }\n"
        "    }\n"
        "}\n",
        encoding="utf-8",
    )


def run_selftest() -> None:
    kwargs = {"ignore_cleanup_errors": True} if sys.version_info >= (3, 10) else {}
    with tempfile.TemporaryDirectory(**kwargs) as tmp:
        repo = Path(tmp)
        _create_android_fixture(repo)

        # 1. init: auto-detects RTL, writes config, scaffolds lint-clean Kotlin files
        init_res = ui_map.cmd_init(repo)
        assert init_res["status"] == "PASS", init_res
        assert init_res["has_rtl"] is True, "Expected values-ar RTL auto-detection"
        assert "light_rtl" in init_res["active_modes"] and "dark_rtl" in init_res["active_modes"], init_res
        capturer_kt = next((p for p in init_res["written_files"] if p.endswith("UiMapFullHeightCapturer.kt")), "")
        suite_kt = next((p for p in init_res["written_files"] if p.endswith("UiMapRoborazziSuiteTest.kt")), "")
        assert capturer_kt and suite_kt, init_res
        for kt_rel in (capturer_kt, suite_kt):
            kt_text = (repo / kt_rel).read_text(encoding="utf-8")
            assert "runBlocking" not in kt_text, f"Scaffolded {kt_rel} must not use runBlocking"
            assert "!!" not in kt_text, f"Scaffolded {kt_rel} must not use !!"
            issues = fast_kt_lint.lint_file(repo / kt_rel)
            hard_errors = [i for i in issues if i.get("severity") == "ERROR"]
            assert not hard_errors, f"Scaffolded {kt_rel} failed fast_kt_lint: {hard_errors}"

        capturer_src = (repo / capturer_kt).read_text(encoding="utf-8")
        suite_src = (repo / suite_kt).read_text(encoding="utf-8")
        assert "CaptureType.Dump" not in capturer_src, "Must use CaptureType.Screenshot (RoborazziOptions()), not CaptureType.Dump"
        assert "RoborazziTaskType.Record" in capturer_src, "Must force RoborazziTaskType.Record so testDebugUnitTest writes PNGs"
        assert "dragUpWithoutFling" in capturer_src and "swipeUp(" not in capturer_src and "bounds.top +" not in capturer_src, "Must use zero-fling local TouchInjectionScope drag"
        assert "detectSemanticOverlayChrome" in capturer_src and "findScrollDelta" in capturer_src, "Must detect floating overlays and match full-overlap scroll delta"
        assert "captureToImage().asAndroidBitmap()" in capturer_src and "Bitmap.Config.ARGB_8888" in capturer_src, "Scroll capture must use in-memory bitmap with ARGB_8888 guard"
        assert "createEmptyComposeRule()" in suite_src and "ActivityScenario.launch" in suite_src, "Suite must isolate each mode in fresh ActivityScenario"
        assert "captureIsolatedPreview" in suite_src and "uimap_comp_root" in suite_src and "captureXmlLayoutBatch" in suite_src, "Suite must isolate every Compose preview and capture XML batches"
        assert "roborazzi.uiMap.filterFile" in suite_src and "roborazzi.uiMap.componentModes" in suite_src, "Suite must support filterFile and componentModes"
        assert "Locale.setDefault" in suite_src and "-port-" in suite_src, "Suite must set Locale.setDefault and explicit portrait qualifier"
        assert "compact_360" in suite_src and "font_135" in suite_src, "Suite must support full mode presets"
        assert "previewIndex" in suite_src, "Suite must distinguish @PreviewParameter indices"

        # 2. Seed simulated full-height Roborazzi PNGs + .meta.json + .uitree.json (with an RTL clip)
        img_root = repo / ".agents" / "ui-map" / "images"
        home_png = img_root / "screens" / "home-screen-content-preview__light_ltr__11111111.png"
        _make_png(home_png, 412, 2400, (30, 60, 120))
        home_png.with_suffix(".meta.json").write_text(
            json.dumps({
                "preview_fqn": "com.demo.app.ui.HomeScreenKt.HomeScreenContentPreview",
                "mode_id": "light_ltr",
                "capture_mode": "scroll_stitch",
                "scroll_pages": 3,
                "truncated_scroll": False,
                "width_px": 412,
                "height_px": 2400,
            }),
            encoding="utf-8",
        )
        Path(str(home_png) + ".uitree.json").write_text(
            json.dumps({
                "screenWidth": 412,
                "screenHeight": 915,
                "root": {
                    "n": 1,
                    "bounds": [0, 0, 412, 915],
                    "children": [
                        {"n": 2, "testTag": "overflow_chip", "bounds": [380, 40, 430, 80], "actions": ["OnClick"]},
                    ],
                },
            }),
            encoding="utf-8",
        )
        dlg_png = img_root / "overlays" / "delete-confirm-dialog-preview__light_ltr__22222222.png"
        _make_png(dlg_png, 412, 520, (90, 30, 60))
        dlg_png.with_suffix(".meta.json").write_text(
            json.dumps({
                "preview_fqn": "com.demo.app.ui.DeleteConfirmDialogKt.DeleteConfirmDialogPreview",
                "mode_id": "light_ltr",
                "capture_mode": "multi_window_overlay",
                "scroll_pages": 1,
            }),
            encoding="utf-8",
        )

        # 3. Initial sync (--graph-only) & verify topology, edges, gaps, bounds, cards, MD, HTML
        sync1 = ui_map.cmd_sync(repo, graph_only=True)
        assert sync1["status"] == "PASS", sync1
        assert sync1["counts"]["screens"] == 4, sync1["counts"]
        assert sync1["counts"]["overlays"] >= 2, sync1["counts"]  # DeleteConfirmDialog + inline ModalBottomSheet
        assert sync1["counts"]["components"] >= 1, sync1["counts"]
        assert sync1["counts"]["captures"] == 2, sync1["counts"]
        assert sync1["counts"]["bounds_issues"] == 1, sync1["counts"]

        map_doc = json.loads((repo / ".agents" / "ui-map" / "ui-map.json").read_text(encoding="utf-8"))
        # Verify stateless ProfileScreenContent folded into ProfileScreen (no duplicate node, no false MISSING_PREVIEW!)
        assert not any(n["name"] == "ProfileScreenContent" for n in map_doc["nodes"].values()), "Stateless companion should fold onto ProfileScreen"
        profile_node = next(n for n in map_doc["nodes"].values() if n["name"] == "ProfileScreen")
        assert len(profile_node["previews"]) == 1 and profile_node["previews"][0]["function_name"] == "ProfileScreenContentDarkPreview", profile_node
        assert not profile_node["gaps"], f"ProfileScreen should have 0 gaps via folded ProfileScreenContent: {profile_node['gaps']}"
        edges = map_doc["edges"]
        assert any(e["kind"] == "USES_COMPONENT" and e["source"].endswith(".ProfileScreen") and e["target"].endswith(".BrandPrimaryButton") for e in edges), edges
        assert any(e["kind"] == "NAVIGATES_TO" and e["source"].endswith(".HomeScreen") and e["target"].endswith(".DetailScreen") for e in edges), edges
        assert any(e["kind"] == "OPENS_OVERLAY" and e["source"].endswith(".HomeScreen") and e["target"].endswith(".DeleteConfirmDialog") for e in edges), edges
        assert any(e["kind"] == "USES_COMPONENT" and e["source"].endswith(".HomeScreen") and e["target"].endswith(".BrandPrimaryButton") for e in edges), edges

        gaps = map_doc["coverage_gaps"]
        assert any(g["code"] == "MISSING_PREVIEW" and g["node_name"] == "SettingsScreen" for g in gaps), gaps
        assert any(g["code"] == "MISSING_STATE_PREVIEW" and g["node_name"] == "HomeScreen" and g.get("state") == "Error" for g in gaps), gaps

        # Status must now be CURRENT
        st_cur = ui_map.cmd_status(repo)
        assert st_cur["status"] == "CURRENT", st_cur

        # Verify shortest navigation path query & scaffold-previews
        path_res = ui_map.cmd_query(repo, path_from="HomeScreen", path_to="DetailScreen")
        assert path_res["hops"] == 1, path_res
        scaf_res = ui_map.cmd_scaffold_previews(repo)
        assert scaf_res["gap_count"] >= 2, scaf_res

        # Verify HTML has zero external CDN scripts/links and escapes </script> XSS safely
        html_text = (repo / ".agents" / "ui-map" / "ui-map.html").read_text(encoding="utf-8")
        assert not re.search(r"<(?:script|link)\b[^>]+https?://", html_text, re.I), "ui-map.html must not load external CDNs"
        assert "</script><!--xss-->" not in html_text, "XSS closing script tag was not escaped in inline JSON"
        assert "Updated in Last Sync" in html_text

        # 4. Shared component edit -> indirect dependency staleness on HomeScreen only!
        btn_path = repo / "core" / "designsystem" / "src" / "main" / "kotlin" / "com" / "demo" / "ds" / "BrandPrimaryButton.kt"
        btn_path.write_text(btn_path.read_text(encoding="utf-8") + "// button corner radius updated\n", encoding="utf-8")
        st_stale = ui_map.cmd_status(repo)
        assert st_stale["status"] == "STALE", st_stale
        assert st_stale["pending_delta"]["modified_dependency"] >= 1, st_stale

        sync2 = ui_map.cmd_sync(repo, graph_only=True)
        assert sync2["delta"]["modified_dependency"] >= 1, sync2["delta"]
        diff2 = ui_map.cmd_diff(repo)
        assert any(item["name"] == "HomeScreen" for item in diff2["indirect_dependency_impact"]), diff2

        # 5. Direct screen edit + new PNG pixels -> diff --montage --pixel-changed-only
        _make_png(home_png, 412, 2400, (180, 40, 40))  # changed pixels!
        sync3 = ui_map.cmd_sync(repo, graph_only=True)
        diff3 = ui_map.cmd_diff(repo, pixel_changed_only=True, montage=True)
        assert len(diff3["updated_captures"]) == 1, diff3
        assert diff3["updated_captures"][0]["node_name"] == "HomeScreen"
        assert diff3["updated_captures"][0]["pixel_changed"] is True
        assert diff3["montage"] and (repo / diff3["montage"]["path"]).is_file(), diff3

        # 6. Deletion test: delete SettingsScreen & DeleteConfirmDialog -> verify auto-pruning of nodes, cards & PNGs!
        (repo / "app" / "src" / "main" / "kotlin" / "com" / "demo" / "app" / "ui" / "SettingsScreen.kt").unlink()
        (repo / "app" / "src" / "main" / "kotlin" / "com" / "demo" / "app" / "ui" / "DeleteConfirmDialog.kt").unlink()
        sync4 = ui_map.cmd_sync(repo, graph_only=True)
        assert sync4["delta"]["deleted"] >= 2, sync4["delta"]
        assert not dlg_png.exists(), "Deleted overlay PNG was not pruned!"
        assert not dlg_png.with_suffix(".meta.json").exists(), "Deleted overlay meta.json was not pruned!"
        map_after = json.loads((repo / ".agents" / "ui-map" / "ui-map.json").read_text(encoding="utf-8"))
        assert not any(n["name"] in ("SettingsScreen", "DeleteConfirmDialog") for n in map_after["nodes"].values())
        assert not any("DeleteConfirmDialog" in (e["source"] + e["target"]) for e in map_after["edges"])

        # 7. open --no-browser returns file:// URI cleanly
        open_res = ui_map.cmd_open(repo, no_browser=True)
        assert open_res["status"] == "PASS" and open_res["url"].startswith("file://"), open_res

        # 8. Safety guard & SessionStart anchor checks
        allow_cfg = pts.evaluate_payload(
            {"tool_name": "write_file", "tool_input": {"Path": ".agents/project-context/ui-map-config.json", "Content": "{}\n"}},
            cwd=repo,
        )
        assert allow_cfg["decision"] == "ALLOW", allow_cfg
        block_hook = pts.evaluate_payload(
            {"tool_name": "write_file", "tool_input": {"Path": ".agents/hooks.json", "Content": "{}\n"}},
            cwd=repo,
        )
        assert block_hook["decision"] == "BLOCK", block_hook

        anchor = ssc.build_session_message(repo)
        assert "UI Neural Map:" in anchor and "ui-map diff --montage" in anchor, anchor

        # 9. Single deleted @Preview on existing Screen + @PreviewParameter index disambiguation + removed mode pruning
        param0_png = img_root / "screens" / "detail-screen-preview__light_ltr__33333333.png"
        param1_png = img_root / "screens" / "detail-screen-preview__p1__light_ltr__44444444.png"
        stale_preview_png = img_root / "screens" / "deleted-preview__light_ltr__55555555.png"
        bad_mode_png = img_root / "screens" / "detail-screen-preview__removed_mode__66666666.png"
        for p, meta_obj in (
            (param0_png, {"preview_fqn": "com.demo.app.ui.DetailScreenKt.DetailScreenPreview", "preview_index": 0, "mode_id": "light_ltr"}),
            (param1_png, {"preview_fqn": "com.demo.app.ui.DetailScreenKt.DetailScreenPreview", "preview_index": 1, "mode_id": "light_ltr"}),
            (stale_preview_png, {"preview_fqn": "com.demo.app.ui.DetailScreenKt.DeletedOldPreview", "mode_id": "light_ltr"}),
            (bad_mode_png, {"preview_fqn": "com.demo.app.ui.DetailScreenKt.DetailScreenPreview", "mode_id": "removed_mode"}),
        ):
            _make_png(p, 412, 915, (50, 100, 150))
            p.with_suffix(".meta.json").write_text(json.dumps(meta_obj), encoding="utf-8")

        sync5 = ui_map.cmd_sync(repo, graph_only=True)
        assert not stale_preview_png.exists(), "Deleted single @Preview PNG was not pruned!"
        assert not bad_mode_png.exists(), "Removed display mode PNG was not pruned!"
        assert param0_png.exists() and param1_png.exists(), "@PreviewParameter index captures should both be preserved"
        map5 = json.loads((repo / ".agents" / "ui-map" / "ui-map.json").read_text(encoding="utf-8"))
        detail_node = next(n for n in map5["nodes"].values() if n["name"] == "DetailScreen")
        detail_states = {c["state"] for c in detail_node["captures"]}
        assert "Default" in detail_states and "Default #1" in detail_states, detail_states

        # 10. KMP androidUnitTest directory detection in init
        with tempfile.TemporaryDirectory(**kwargs) as kmp_tmp:
            kmp_repo = Path(kmp_tmp)
            (kmp_repo / "composeApp" / "src" / "androidUnitTest" / "kotlin").mkdir(parents=True)
            kmp_init = ui_map.cmd_init(kmp_repo, module=":composeApp")
            assert any("composeApp/src/androidUnitTest/kotlin/" in f for f in kmp_init["written_files"]), kmp_init

        # 11. Failed Roborazzi capture must keep status STALE (never falsely mark CURRENT!)
        detail_kt = repo / "app" / "src" / "main" / "kotlin" / "com" / "demo" / "app" / "ui" / "DetailScreen.kt"
        detail_kt.write_text(detail_kt.read_text(encoding="utf-8") + "// trigger stale\n", encoding="utf-8")
        orig_runner = ui_map._run_targeted_roborazzi
        try:
            ui_map._run_targeted_roborazzi = lambda *_a, **_kw: {"ran": True, "ok": False, "exit_code": 1, "task": ":app:testDebugUnitTest"}
            failed_sync = ui_map.cmd_sync(repo, graph_only=False)
            assert failed_sync["status"] == "FAIL" and failed_sync["exit_code"] == 1, failed_sync
            assert ui_map.cmd_status(repo)["status"] == "STALE", "Failed Roborazzi sync must NOT mark map CURRENT!"
        finally:
            ui_map._run_targeted_roborazzi = orig_runner

        # 12. Preview capture error `.meta.json` (no PNG) is preserved as `capture_errors` & stale montage cleaned on next sync
        err_meta = img_root / "screens" / "profile-crash__light_ltr__77777777.meta.json"
        err_meta.write_text(
            json.dumps({
                "preview_fqn": "com.demo.app.ui.ProfileScreenKt.ProfileScreenContentDarkPreview",
                "mode_id": "light_ltr",
                "capture_mode": "error",
                "error": "IllegalStateException: missing preview CompositionLocal",
            }),
            encoding="utf-8",
        )
        montage_file = repo / ".agents" / "ui-map" / "last-sync-montage.png"
        _make_png(montage_file, 120, 120, (20, 20, 20))
        assert montage_file.is_file(), "Stale montage should exist before sync6"
        sync6 = ui_map.cmd_sync(repo, graph_only=True)
        assert not montage_file.exists(), "Stale last-sync-montage.png must be removed on next sync!"
        assert err_meta.is_file(), "Error-bearing .meta.json should be preserved for diagnostics"
        assert sync6["counts"]["capture_errors"] == 1, sync6["counts"]
        map6 = json.loads((repo / ".agents" / "ui-map" / "ui-map.json").read_text(encoding="utf-8"))
        prof6 = next(n for n in map6["nodes"].values() if n["name"] == "ProfileScreen")
        assert len(prof6["capture_errors"]) == 1 and "CompositionLocal" in prof6["capture_errors"][0]["error"], prof6

        # 13. Cross-package same-name preview & screen disambiguation (no collision!)
        other_dir = repo / "app" / "src" / "main" / "kotlin" / "com" / "demo" / "other"
        other_dir.mkdir(parents=True, exist_ok=True)
        (other_dir / "DetailScreen.kt").write_text(
            "package com.demo.other\nimport androidx.compose.runtime.Composable\nimport androidx.compose.ui.tooling.preview.Preview\n"
            "@Composable fun DetailScreen() {}\n"
            "@Preview @Composable private fun DetailScreenPreview() { DetailScreen() }\n",
            encoding="utf-8",
        )
        other_png = img_root / "screens" / "other-detail__light_ltr__88888888.png"
        _make_png(other_png, 412, 915, (10, 120, 80))
        other_png.with_suffix(".meta.json").write_text(
            json.dumps({"preview_fqn": "com.demo.other.DetailScreenKt.DetailScreenPreview", "mode_id": "light_ltr"}),
            encoding="utf-8",
        )
        sync7 = ui_map.cmd_sync(repo, graph_only=True)
        map7 = json.loads((repo / ".agents" / "ui-map" / "ui-map.json").read_text(encoding="utf-8"))
        other_node = map7["nodes"]["com.demo.other.DetailScreen"]
        orig_node = map7["nodes"]["com.demo.app.ui.DetailScreen"]
        assert len(other_node["captures"]) == 1 and other_node["captures"][0]["png_rel"].endswith("88888888.png"), other_node
        assert all(not c["png_rel"].endswith("88888888.png") for c in orig_node["captures"]), orig_node

        # 14. Fast 24-byte IHDR PNG reader + incremental card writes + 4h warm-daemon constant
        import run_gradle_task
        assert run_gradle_task.WARM_DAEMON_DEFAULT_MAX_HOLD_SEC == 14400.0, run_gradle_task.WARM_DAEMON_DEFAULT_MAX_HOLD_SEC
        assert ui_map._read_png_dimensions_fast(home_png) == (412, 2400)
        bad_png = repo / ".agents" / "ui-map" / "corrupt.tmp"
        bad_png.write_bytes(b"not-a-png")
        assert ui_map._read_png_dimensions_fast(bad_png) == (0, 0)
        bad_png.unlink(missing_ok=True)
        # Settle all nodes to UNCHANGED + pixel_changed=False first, then verify a true no-op sync rewrites ZERO cards.
        ui_map.cmd_sync(repo, graph_only=True)
        card_files = sorted((repo / ".agents" / "ui-map" / "cards").glob("*.json"))
        assert card_files, "Expected generated card JSON files"
        mtimes_before = {cf.name: cf.stat().st_mtime_ns for cf in card_files}
        ui_map.cmd_sync(repo, graph_only=True)
        for cf in card_files:
            assert cf.stat().st_mtime_ns == mtimes_before[cf.name], f"Unchanged card JSON was unnecessarily rewritten: {cf.name}"

        # 15. ReDoS / catastrophic backtracking regression test on heavy multi-annotation Kotlin file
        import time
        import _ui_map_extractor as ui_ex
        adversarial_kt = (
            "package com.demo.stress\n"
            + "".join(
                f'@Suppress("UnusedPrivateMember", "LongMethod", "MagicNumber", "a(b)c{i}")\n'
                f'@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)\n'
                f'@Serializable\ndata class Payload{i}(val a: String = "x(y)z", val b: List<Int> = emptyList())\n'
                for i in range(60)
            )
            + '@Preview(name = "Stress (Dark, AR)", device = "spec:width=412dp,height=915dp")\n'
            + "@Composable private fun StressScreenPreview() { StressScreen() }\n"
            + "@Composable fun StressScreen() {}\n"
        )
        t0 = time.perf_counter()
        decls = ui_ex._iter_annotated_functions(adversarial_kt)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert elapsed_ms < 250.0, f"Extractor scanner too slow ({elapsed_ms:.1f}ms) — possible backtracking!"
        assert any(fn == "StressScreenPreview" for _, fn, _, _, _ in decls), decls
        assert any(fn == "StressScreen" for _, fn, _, _, _ in decls), decls

        # 16. Auto-init on sync, bootstrap_ui_map, and preflight auto-sync (UI delta only; 0ms on non-UI / --staged)
        with tempfile.TemporaryDirectory() as auto_tmp:
            auto_repo = Path(auto_tmp)
            (auto_repo / ".agents").mkdir(parents=True)
            (auto_repo / "app" / "src" / "main" / "kotlin" / "com" / "auto" / "ui").mkdir(parents=True)
            (auto_repo / "app" / "src" / "main" / "kotlin" / "com" / "auto" / "data").mkdir(parents=True)
            (auto_repo / "app" / "src" / "main" / "kotlin" / "com" / "auto" / "ui" / "FeedScreen.kt").write_text(
                "package com.auto.ui\nimport androidx.compose.runtime.Composable\n"
                "@Composable fun FeedScreen() {}\n",
                encoding="utf-8",
            )
            (auto_repo / "app" / "src" / "main" / "kotlin" / "com" / "auto" / "data" / "FeedRepository.kt").write_text(
                "package com.auto.data\nclass FeedRepository { fun load(): Int = 1 }\n",
                encoding="utf-8",
            )
            # Non-UI edit must NOT trigger auto-sync
            assert ui_map.auto_sync_graph_if_ui_delta(
                auto_repo,
                ["app/src/main/kotlin/com/auto/data/FeedRepository.kt"],
                [],
            ) is None, "Non-UI edit must skip auto-sync!"
            assert not (auto_repo / ".agents" / "ui-map" / "ui-map.json").exists()

            # UI edit triggers auto-init + graph sync automatically
            auto_res = ui_map.auto_sync_graph_if_ui_delta(
                auto_repo,
                ["app/src/main/kotlin/com/auto/ui/FeedScreen.kt"],
                [],
            )
            assert auto_res is not None and auto_res["status"] == "PASS", auto_res
            assert (auto_repo / ".agents" / "project-context" / "ui-map-config.json").is_file(), "Auto-init config missing!"
            assert (auto_repo / ".agents" / "ui-map" / "ui-map.html").is_file(), "Auto-synced HTML missing!"
            assert auto_res["counts"]["screens"] == 1, auto_res["counts"]

            # preflight_check.run_checks auto-syncs on working-tree UI edit, NEVER on --staged
            import shutil
            import preflight_check
            shutil.rmtree(auto_repo / ".agents" / "ui-map", ignore_errors=True)
            pf_staged = preflight_check.run_checks(
                auto_repo,
                staged=True,
                explicit_files=["app/src/main/kotlin/com/auto/ui/FeedScreen.kt"],
                no_cache=True,
                verbose=False,
            )
            assert "ui_map_auto_sync" not in pf_staged.get("steps", {}), pf_staged
            assert not (auto_repo / ".agents" / "ui-map" / "ui-map.json").exists(), "--staged must remain read-only!"

            pf_wt = preflight_check.run_checks(
                auto_repo,
                staged=False,
                explicit_files=["app/src/main/kotlin/com/auto/ui/FeedScreen.kt"],
                no_cache=True,
                verbose=False,
            )
            assert pf_wt.get("steps", {}).get("ui_map_auto_sync", {}).get("screens") == 1, pf_wt
            assert (auto_repo / ".agents" / "ui-map" / "ui-map.json").is_file(), "preflight check must auto-sync ui-map!"

            # bootstrap_ui_map skips pure non-UI repos cleanly
            with tempfile.TemporaryDirectory() as non_ui_tmp:
                non_ui_repo = Path(non_ui_tmp)
                (non_ui_repo / ".agents").mkdir(parents=True)
                (non_ui_repo / "core" / "src" / "main" / "kotlin").mkdir(parents=True)
                (non_ui_repo / "core" / "src" / "main" / "kotlin" / "MathUtil.kt").write_text(
                    "package com.core\nobject MathUtil { fun add(a: Int, b: Int) = a + b }\n",
                    encoding="utf-8",
                )
                skip_res = ui_map.bootstrap_ui_map(non_ui_repo)
                assert skip_res["status"] == "SKIPPED", skip_res
                assert not (non_ui_repo / ".agents" / "ui-map").exists()

        # 17. Ranked search (--find), full link & 2-hop blast radius (--links --depth 2), and HTML search/isolate explorer
        q_find = ui_map.cmd_query(repo, find="Primary")
        assert q_find["status"] == "PASS" and q_find["results"], q_find
        assert q_find["results"][0]["name"] == "BrandPrimaryButton", q_find["results"][0]
        assert q_find["results"][0]["link_counts"]["used_by"] >= 1, q_find["results"][0]

        q_links = ui_map.cmd_query(repo, links="HomeScreen", depth=2)
        assert q_links["status"] == "PASS" and q_links["node"]["name"] == "HomeScreen", q_links
        assert any(r["to_name"] == "DetailScreen" for r in q_links["node"]["outgoing_routes"]), q_links["node"]
        assert any("ModalBottomSheet" in o["overlay_name"] for o in q_links["node"]["opens_overlays"]), q_links["node"]
        assert any(c["component_name"] == "BrandPrimaryButton" for c in q_links["node"]["used_components"]), q_links["node"]
        assert "transitive_reachable_screens" in q_links["node"], q_links["node"]

        q_comp_links = ui_map.cmd_query(repo, links="BrandPrimaryButton", depth=2)
        assert q_comp_links["status"] == "PASS" and q_comp_links["node"]["used_by"], q_comp_links["node"]
        assert "transitive_used_by" in q_comp_links["node"], q_comp_links["node"]

        html_out = (repo / ".agents" / "ui-map" / "ui-map.html").read_text(encoding="utf-8")
        for marker in ("search-dropdown", "toggle-isolate", "focus-banner", "btn-back", "computeIsolatedPositions", "rankedSearch"):
            assert marker in html_out, f"Missing interactive explorer feature '{marker}' in ui-map.html"

        # 18. Hybrid Compose + XML Views + Pure-XML templates, layout folding, <include>, qualifier variants, Java host & XML PNG prune
        res_layout = repo / "app" / "src" / "main" / "res" / "layout"
        res_layout_land = repo / "app" / "src" / "main" / "res" / "layout-land"
        res_layout.mkdir(parents=True, exist_ok=True)
        res_layout_land.mkdir(parents=True, exist_ok=True)
        (res_layout / "view_promo_banner.xml").write_text(
            '<merge xmlns:android="http://schemas.android.com/apk/res/android">\n'
            '    <TextView android:layout_width="match_parent" android:layout_height="wrap_content" android:text="@string/promo_title" />\n'
            '</merge>\n',
            encoding="utf-8",
        )
        (res_layout / "activity_legacy.xml").write_text(
            '<ScrollView xmlns:android="http://schemas.android.com/apk/res/android" xmlns:tools="http://schemas.android.com/tools" tools:context=".ui.LegacyActivity">\n'
            '    <LinearLayout android:layout_width="match_parent" android:layout_height="wrap_content" android:orientation="vertical">\n'
            '        <include layout="@layout/view_promo_banner" />\n'
            '    </LinearLayout>\n'
            '</ScrollView>\n',
            encoding="utf-8",
        )
        (res_layout_land / "activity_legacy.xml").write_text(
            '<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android" android:layout_width="match_parent" android:layout_height="wrap_content" />\n',
            encoding="utf-8",
        )
        (res_layout / "dialog_xml_confirm.xml").write_text(
            '<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android" android:layout_width="match_parent" android:layout_height="wrap_content" />\n',
            encoding="utf-8",
        )
        legacy_kt = repo / "app" / "src" / "main" / "kotlin" / "com" / "demo" / "app" / "ui" / "LegacyActivity.kt"
        legacy_kt.write_text(
            "package com.demo.app.ui\n"
            "import androidx.appcompat.app.AppCompatActivity\n"
            "import android.os.Bundle\n"
            "class LegacyActivity : AppCompatActivity() {\n"
            "    override fun onCreate(savedInstanceState: Bundle?) {\n"
            "        super.onCreate(savedInstanceState)\n"
            "        setContentView(R.layout.activity_legacy)\n"
            "    }\n"
            "}\n",
            encoding="utf-8",
        )
        java_dir = repo / "app" / "src" / "main" / "java" / "com" / "demo" / "legacy"
        java_dir.mkdir(parents=True, exist_ok=True)
        (java_dir / "JavaSettingsActivity.java").write_text(
            "package com.demo.legacy;\n"
            "import androidx.appcompat.app.AppCompatActivity;\n"
            "public class JavaSettingsActivity extends AppCompatActivity {}\n",
            encoding="utf-8",
        )

        # Relevant path checks for XML layout qualifier variants & Java Activity
        assert ui_map.is_ui_map_relevant_path(repo, "app/src/main/res/layout-land/activity_legacy.xml")
        assert ui_map.is_ui_map_relevant_path(repo, "app/src/main/java/com/demo/legacy/JavaSettingsActivity.java")

        # Add simulated XML PNG captures for activity_legacy and dialog_xml_confirm
        xml_act_png = img_root / "screens" / "activity-legacy__light_ltr__99991111.png"
        _make_png(xml_act_png, 412, 1850, (40, 80, 140))
        xml_act_png.with_suffix(".meta.json").write_text(
            json.dumps({"node_id": "com.demo.app.ui.LegacyActivity", "xml_layout": "activity_legacy", "mode_id": "light_ltr", "capture_mode": "xml_full_height"}),
            encoding="utf-8",
        )
        xml_dlg_png = img_root / "overlays" / "dialog-xml-confirm__light_ltr__99992222.png"
        _make_png(xml_dlg_png, 412, 420, (120, 60, 160))
        xml_dlg_png.with_suffix(".meta.json").write_text(
            json.dumps({"node_id": "xml.layout.dialog_xml_confirm", "xml_layout": "dialog_xml_confirm", "mode_id": "light_ltr", "capture_mode": "xml_full_height"}),
            encoding="utf-8",
        )

        sync_xml = ui_map.cmd_sync(repo, graph_only=True)
        assert sync_xml["status"] == "PASS" and sync_xml["counts"]["xml_layouts"] >= 3, sync_xml["counts"]
        map_xml = json.loads((repo / ".agents" / "ui-map" / "ui-map.json").read_text(encoding="utf-8"))
        leg_node = map_xml["nodes"]["com.demo.app.ui.LegacyActivity"]
        assert leg_node["xml_layout"] == "activity_legacy" and leg_node["ui_framework"] == "xml", leg_node
        assert not any(g["code"] == "MISSING_PREVIEW" for g in leg_node["gaps"]), "XML layout must not emit false MISSING_PREVIEW gap!"
        assert len(leg_node["captures"]) == 1 and leg_node["captures"][0]["height_px"] == 1850, leg_node["captures"]
        assert "com.demo.legacy.JavaSettingsActivity" in map_xml["nodes"], "Java Activity host missing!"
        assert any(e["source"] == "com.demo.app.ui.LegacyActivity" and e["target"] == "xml.layout.view_promo_banner" and e["kind"] == "USES_COMPONENT" for e in map_xml["edges"]), map_xml["edges"]

        # Editing landscape qualifier variant must mark LegacyActivity MODIFIED_DIRECT
        (res_layout_land / "activity_legacy.xml").write_text(
            '<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android" android:layout_width="match_parent" android:layout_height="wrap_content"><TextView android:layout_width="wrap_content" android:layout_height="wrap_content"/></LinearLayout>\n',
            encoding="utf-8",
        )
        sync_land = ui_map.cmd_sync(repo, graph_only=True)
        assert sync_land["delta"]["modified_direct"] >= 1, sync_land["delta"]

        # Deleting dialog_xml_confirm.xml must prune its node AND its PNG
        (res_layout / "dialog_xml_confirm.xml").unlink()
        sync_xml_del = ui_map.cmd_sync(repo, graph_only=True)
        assert not xml_dlg_png.exists(), "Deleted XML layout PNG must be pruned!"
        assert "xml.layout.dialog_xml_confirm" in sync_xml_del["delta"] or sync_xml_del["delta"]["deleted"] >= 1, sync_xml_del["delta"]

        # Pure-XML templates must contain ZERO Compose imports and pass fast_kt_lint cleanly
        import _ui_map_templates as ui_tpl
        pure_cap = ui_tpl.render_full_height_capturer_kt("com.xmlonly.app", include_compose=False)
        pure_suite = ui_tpl.render_roborazzi_suite_kt("com.xmlonly.app", ["com.xmlonly.app"], True, include_compose=False)
        assert "androidx.compose" not in pure_cap and "androidx.compose" not in pure_suite
        assert "ComposablePreviewScanner" not in pure_suite
        with tempfile.TemporaryDirectory() as lint_tmp:
            p_cap = Path(lint_tmp) / "UiMapFullHeightCapturer.kt"
            p_ste = Path(lint_tmp) / "UiMapRoborazziSuiteTest.kt"
            p_cap.write_text(pure_cap, encoding="utf-8")
            p_ste.write_text(pure_suite, encoding="utf-8")
            for kp in (p_cap, p_ste):
                errs = [v for v in fast_kt_lint.lint_file(kp) if v.severity == "ERROR"]
                assert not errs, f"Pure-XML template lint errors in {kp.name}: {errs}"

        # 19. Explicit --modes parsing, --resume (skipExisting), locale dedup, annotateImage=false & run_tests_gate._test_source fix
        cfg_sample = ui_tpl.build_default_config(packages=["com.demo"], has_rtl=True, roborazzi_installed=True)
        assert ui_map._resolve_active_modes(cfg_sample, "dark_ltr") == ["dark_ltr"]
        assert ui_map._resolve_active_modes(cfg_sample, "light_rtl,dark_rtl") == ["light_rtl", "dark_rtl"]
        assert "skipExisting" in suite_src and "matchesExplicitLocale" in suite_src
        assert "annotateImage = false" in ui_tpl.render_full_height_capturer_kt("com.demo", include_compose=True)
        import run_tests_gate
        with tempfile.TemporaryDirectory() as rtg_tmp:
            rtg_repo = Path(rtg_tmp)
            tfile = rtg_repo / "shared" / "src" / "androidHostTest" / "kotlin" / "com" / "demo" / "ThemeUiTest.kt"
            tfile.parent.mkdir(parents=True)
            tfile.write_text("class ThemeUiTest\n", encoding="utf-8")
            matched = run_tests_gate._filter_tasks_for_test_patterns(
                rtg_repo,
                [":androidApp:testDebugUnitTest", ":shared:testAndroidHostTest"],
                ["com.demo.ThemeUiTest"],
            )
            assert matched == [":shared:testAndroidHostTest"], matched

    print("[PASS] _ui_map_selftest: all 19 UI Neural Map checks passed.")


if __name__ == "__main__":
    run_selftest()
