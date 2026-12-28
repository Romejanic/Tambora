"""INSTALL.txt of the Windows package, and its check: every file it names is in the package, every menu path it names is backed by the
user interface code in the package. Facts that can change (Vulkan needs, tiers, messages) are read from the sources when the package is built."""
import ast, re
from package import ROOT

TOP = 'blender-5.3.1-windows-x64'; UI = f'{TOP}/5.3/scripts/startup/bl_ui'; PKG = f'{TOP}/5.3/scripts/addons_core/bl_pkg'; EXT = f'{TOP}/5.3/extensions/system/tambora'
# menu path as written in the guide -> (file in the package, text that file must contain) for each step
MENUS = {
    'Render Properties > Render Engine': [(f'{UI}/properties_render.py', 'layout.prop(rd, "engine", text="Render Engine")')],
    'Render Properties > Performance': [(f'{EXT}/ui.py', "bl_label = 'Performance'"), (f'{EXT}/ui.py', "shaders.draw_status(c)"),
                                        (f'{EXT}/shaders.py', "text='Prepare Shaders Now'"), (f'{EXT}/shaders.py', "name='Prepare Shaders in the Background'")],
    'Render > Render Image': [(f'{UI}/space_topbar.py', 'text="Render Image"')],
    'Render Properties > Sampling > Render > Quality': [(f'{EXT}/ui.py', "bl_label = 'Sampling'"), (f'{EXT}/ui.py', "bl_label = 'Render'"), (f'{EXT}/properties.py', "EnumProperty(name='Quality'")],
    'Render Properties > Sampling > Viewport > Quality': [(f'{EXT}/ui.py', "bl_label = 'Viewport'"), (f'{EXT}/properties.py', "preview_tier: EnumProperty(name='Quality'")],
    'Render Properties > Advanced': [(f'{EXT}/ui.py', "bl_label = 'Advanced'"), (f'{EXT}/ui.py', "'show_path_tiers'"), (f'{EXT}/properties.py', "name='Show Path Traced Tiers'")],
    'Render > Preview Animation': [(f'{EXT}/preview.py', "bl_label = 'Preview Animation'"), (f'{EXT}/preview.py', 'TOPBAR_MT_render.append')],
    'Render > Fast Animation': [(f'{EXT}/preview.py', "bl_label = 'Fast Animation'"), (f'{EXT}/preview.py', 'f[0] = _render_menu')],
    'Render Properties > Sampling > Preview Animation': [(f'{EXT}/ui.py', "bl_label = 'Preview Animation'; bl_parent_id = 'TAMBORA_RENDER_PT_sampling'"), (f'{EXT}/ui.py', "l.prop(t, 'animation_quality')"), (f'{EXT}/properties.py', "animation_quality: EnumProperty(name='Quality'")],
    'Edit > Preferences': [(f'{UI}/space_topbar.py', 'layout.operator("screen.userpref_show", text="Preferences...", icon=\'PREFERENCES\')')],
    'Get Extensions > Install from Disk': [(f'{PKG}/bl_extension_ui.py', 'row_b.menu("USERPREF_MT_extensions_settings"'), (f'{PKG}/bl_extension_ui.py', 'layout.operator("extensions.package_install_files", text="Install from Disk...")')],
    'Window > Toggle System Console': [(f'{UI}/space_topbar.py', 'layout.operator("wm.console_toggle", icon=\'CONSOLE\')')],
}


def facts():
    """What the code says: Vulkan version and ray tracing extensions (gpu.cpp), tiers (properties.py), the warning without ray tracing (engine.py)."""
    g = (ROOT / 'src/core/gpu.cpp').read_text('utf-8'); v = re.search(r'volkGetInstanceVersion\(\) < VK_API_VERSION_(\d)_(\d)', g)
    rt = re.findall(r'hasExt\(ep, "(VK_KHR_[a-z_]+)"\)', re.search(r'const bool rtExt = (.*);', g)[1])
    p = (ROOT / 'addon/tambora/properties.py').read_text('utf-8'); tiers = ast.literal_eval(re.search(r'^TIERS = (\(.*?\)\))\n', p, re.M | re.S)[1])
    no_rt = ast.literal_eval(re.search(r"^NO_RT = ('.*')$", (ROOT / 'addon/tambora/engine.py').read_text('utf-8'), re.M)[1])
    return dict(vulkan=f'{v[1]}.{v[2]}', rt=rt, tiers=[(t[1], t[2]) for t in tiers if t[0] not in ('ACCUMULATE', 'PATH_PREVIEW')], no_rt=no_rt)


def text(blender_sha, size_gb, ext_zip):
    f = facts(); tiers = '\n'.join(f'     - {n}: {d}.' for n, d in f['tiers'])
    return f'''TAMBORA FOR BLENDER 5.3.1 (WINDOWS, 64 BIT) - HOW TO INSTALL
UNTESTED ON WINDOWS: this package was built and checked on Linux and tried under Wine, never on a real Windows PC.

1. What this is
   Blender 5.3.1 with the Tambora render engine built in. Nothing needs to be installed: unpack the zip and start Blender.
   The Blender files are the official ones from blender.org, unchanged (SHA-256 of the official zip: {blender_sha}).

2. What you need
   - 64-bit Windows 10 or 11.
   - A graphics driver with Vulkan {f['vulkan']}. For every quality tier except "Raster", the card and driver must also offer Vulkan ray tracing
     ({', '.join(f['rt'])}). Cards that usually do with a current driver: NVIDIA GeForce RTX, AMD Radeon RX 6000 or newer, Intel Arc.
     Update the graphics driver before the first start.
   - About {size_gb:.1f} GB of free disk space for the unpacked folder.

3. Unpack
   Right-click the zip, choose "Extract All", and pick a folder that you may write to, for example in your Documents folder.
   Not "C:\\Program Files": Blender keeps its settings inside the unpacked folder and must be able to write there.
   Folder names with spaces or accented letters work (tested under Wine).

4. Start
   Open the unpacked folder, then the folder `{TOP}`, and double-click `blender.exe`.

5. First picture
   Tambora is already the render engine: see Render Properties > Render Engine (the Properties editor on the right, tab with the camera back).
   Press F12 (or Render > Render Image) to render the picture of the scene camera.
   For a live picture in the 3D Viewport, switch its shading to "Rendered" (the rightmost of the four round buttons at its top right).
   Quality tiers, chosen in Render Properties > Sampling > Render > Quality (final picture) and Render Properties > Sampling > Viewport > Quality (live picture):
{tiers}
   Two slow path traced tiers for comparisons are hidden. The box "Show Path Traced Tiers" that brings them back is in Render Properties > Advanced.
   For a finished animation in little time use Render > Fast Animation, right below Render Animation: Ultra Speed with 8 samples a frame and more where something changes, saved as the Output properties say.
   For a quick video of the whole animation use Render > Preview Animation. It looks like the viewport and is saved next to the render output. Quality "Fine" (Render Properties > Sampling > Preview Animation) is slower and close to a final render.
   NVIDIA and AMD cards with a recent driver encode this video themselves; then Blender shows only a small picture while it renders. On other cards Blender writes the video, which takes longer and has no sound.

6. Use it in a Blender 5.3.1 you already have, instead
   Use `{ext_zip}` from this zip: Edit > Preferences, then Get Extensions > Install from Disk (behind the small arrow at the top right),
   choose that file. Then pick Tambora in Render Properties > Render Engine. (Tested under Wine with an unchanged Blender 5.3.1.)

7. Settings and shader cache
   Tambora prepares shaders for the active scene in the background. Your first render may take longer.
   "Prepare Shaders Now" also prepares the general set for other scenes. This can take several minutes.
   You can open Render Properties > Performance, check progress, turn off "Prepare Shaders in the Background", or click "Prepare Shaders Now".
   The portable copy keeps settings in `{TOP}\\portable`. Compiled shaders go in its "config\\tambora_cache\\shaders" folder.
   The extension installed from disk uses the "tambora_cache\\shaders" folder in your existing Blender configuration.
   If the configuration folder is read-only, Tambora tries "%LOCALAPPDATA%\\Tambora" and then "%TEMP%\\tambora_cache".

8. Compare the speed with Cycles
   Double-click `{TOP}\\Speed Test.bat`. It renders one picture with Cycles and with Tambora on your graphics card and shows how long each takes.
   The first renders prepare shaders and are not counted, so the test can take several minutes. Close other programs that use the graphics card.
   To test a scene of your own, drop its .blend file onto "Speed Test.bat"; the file is not changed.
   Times and pictures are saved in the folder "speed-test-results" beside it.

9. Remove
   Close Blender and delete the unpacked folder to remove the portable copy. To remove a separately installed extension,
   open Edit > Preferences, then uninstall Tambora from the Add-ons list. You can delete the shader cache while Blender is closed.

10. If something goes wrong
   - No ray tracing on this card or driver: Tambora renders with the Raster tier and reports:
     "{f['no_rt']}". Update the driver; if the message stays, the card has no ray tracing.
   - Black picture: the scene needs a light or a bright World (as with Cycles). Check that the camera sees the objects.
   - Error about Vulkan or the GPU: update the graphics driver from the card maker's website and restart Windows.
   - To read Tambora's messages: Window > Toggle System Console opens a console window; Tambora's lines start with "Tambora" or "[tambora]".
   - For a full log: close Blender and double-click `{TOP}\\blender_debug_gpu.cmd`. After you close Blender, Explorer opens
     "%TEMP%\\blender\\debug_logs" with blender_debug_output.txt and blender_system_info.txt.

11. Licences
   Blender: GNU GPL 3 or later, see `{TOP}\\license`. Tambora (GPL 3 or later) and its third-party parts: see `{TOP}\\tambora-licenses`.
'''


def check(guide, names, read):
    """-> list of problems. names: every path in the zip (a file name may be relative to the Blender folder); read(path) -> text of a file in the zip."""
    bad = [] if guide.strip() else ['the guide is empty']
    have = set(names) | {n.rstrip('/') for n in names} | {p for n in names for p in [n.rsplit('/', k)[0] for k in range(1, n.count('/') + 1)]}  # folders too
    for f in re.findall(r'`([^`]+)`', guide):
        if not {f.replace('\\', '/'), f'{TOP}/' + f.replace('\\', '/')} & have: bad.append(f'file not in the package: {f}')
    used = set()
    for line in guide.splitlines():
        for m in re.finditer(r'(?:[A-Z]\w*(?: (?:from|to|of|and))?(?: [A-Z]\w*)*)(?: > [A-Z]\w*(?: (?:from|to|of|and))?(?: [A-Z]\w*)*)+', line):
            p = m[0].strip(); k = p if p in MENUS else None
            if k is None: bad.append(f'menu path without proof: {p}'); continue
            used.add(k)
            for f, s in MENUS[k]:
                if s not in read(f): bad.append(f'{p}: {f} does not contain {s!r}')
    return bad
