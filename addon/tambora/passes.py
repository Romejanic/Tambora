"""Render passes: which ones a view layer asks for, under the names Cycles uses (compositor files keep working)."""
from . import binding as B
from .util import get, murmur3

_SIMPLE = (  # view layer property, pass name, channel ids, socket type, library pass
    ('use_pass_z', 'Depth', 'Z', 'VALUE', 'DEPTH'), ('use_pass_mist', 'Mist', 'Z', 'VALUE', 'MIST'), ('use_pass_position', 'Position', 'XYZ', 'VECTOR', 'POSITION'), ('use_pass_normal', 'Normal', 'XYZ', 'VECTOR', 'NORMAL'),
    ('use_pass_vector', 'Vector', 'XYZW', 'VECTOR', 'VECTOR'), ('use_pass_uv', 'UV', 'UVA', 'VECTOR', 'UV'), ('use_pass_object_index', 'Object Index', 'X', 'VALUE', 'OBJECT_INDEX'), ('use_pass_material_index', 'Material Index', 'X', 'VALUE', 'MATERIAL_INDEX'),
    ('use_pass_diffuse_direct', 'Diffuse Direct', 'RGB', 'COLOR', 'DIFF_DIR'), ('use_pass_diffuse_indirect', 'Diffuse Indirect', 'RGB', 'COLOR', 'DIFF_IND'), ('use_pass_diffuse_color', 'Diffuse Color', 'RGB', 'COLOR', 'DIFF_COL'),
    ('use_pass_glossy_direct', 'Glossy Direct', 'RGB', 'COLOR', 'GLOSS_DIR'), ('use_pass_glossy_indirect', 'Glossy Indirect', 'RGB', 'COLOR', 'GLOSS_IND'), ('use_pass_glossy_color', 'Glossy Color', 'RGB', 'COLOR', 'GLOSS_COL'),
    ('use_pass_transmission_direct', 'Transmission Direct', 'RGB', 'COLOR', 'TRANS_DIR'), ('use_pass_transmission_indirect', 'Transmission Indirect', 'RGB', 'COLOR', 'TRANS_IND'), ('use_pass_transmission_color', 'Transmission Color', 'RGB', 'COLOR', 'TRANS_COL'),
    ('cycles.use_pass_volume_direct', 'Volume Direct', 'RGB', 'COLOR', 'VOLUME_DIR'), ('cycles.use_pass_volume_indirect', 'Volume Indirect', 'RGB', 'COLOR', 'VOLUME_IND'), ('use_pass_emit', 'Emission', 'RGB', 'COLOR', 'EMIT'), ('use_pass_environment', 'Environment', 'RGB', 'COLOR', 'ENV'),
    ('use_pass_ambient_occlusion', 'Ambient Occlusion', 'RGB', 'COLOR', 'AO'), ('cycles.use_pass_shadow_catcher', 'Shadow Catcher', 'RGB', 'COLOR', 'SHADOW_CATCHER'), ('cycles.pass_debug_sample_count', 'Debug Sample Count', 'X', 'VALUE', 'SAMPLE_COUNT'),
    ('cycles.denoising_store_passes', 'Noisy Image', 'RGBA', 'COLOR', 'NOISY'), ('cycles.denoising_store_passes', 'Denoising Albedo', 'RGB', 'COLOR', 'DENOISE_ALBEDO'), ('cycles.denoising_store_passes', 'Denoising Normal', 'XYZ', 'VECTOR', 'DENOISE_NORMAL'))
_CRYPTO = (('use_pass_cryptomatte_object', 'CryptoObject', 'CRYPTO_OBJECT'), ('use_pass_cryptomatte_material', 'CryptoMaterial', 'CRYPTO_MATERIAL'), ('use_pass_cryptomatte_asset', 'CryptoAsset', 'CRYPTO_ASSET'))


class Pass:
    """channels: what Blender stores. read: channels requested from the library, offset: first one that belongs to this pass."""
    __slots__ = ('name', 'ids', 'type', 'id', 'read', 'offset')
    def __init__(self, name, ids, type, id, read=0, offset=0): self.name, self.ids, self.type, self.id, self.read, self.offset = name, ids, type, id, read or len(ids), offset


def wanted(view_layer, scene=None):
    """scene: Cycles offers the picture before the denoiser whenever it denoises. Here too, but only to a file with a compositor: nothing else asks for it, and copying it takes time."""
    noisy = getattr(scene, 'compositing_node_group', None) and get(scene, 'cycles.use_denoising', False) and get(view_layer, 'cycles.use_denoising', False)
    out = [Pass('Combined', 'RGBA', 'COLOR', B.TB_PASS_COMBINED)]
    out += [Pass(n, ids, t, B.enums['TB_PASS_' + p]) for prop, n, ids, t, p in _SIMPLE if get(view_layer, prop, False) or noisy and p == 'NOISY']
    levels = crypto_levels(view_layer)
    for prop, n, p in _CRYPTO:
        if getattr(view_layer, prop): out += [Pass(f'{n}{i:02d}', 'rgba', 'COLOR', B.enums['TB_PASS_' + p], 4 * levels, 4 * i) for i in range(levels)]
    out += [Pass('Combined_' + g.name, 'RGB', 'COLOR', B.TB_PASS_LIGHTGROUP0 + i) for i, g in enumerate(view_layer.lightgroups[:64])]
    out += [Pass(a.name, 'X' if a.type == 'VALUE' else 'RGBA', 'VALUE' if a.type == 'VALUE' else 'COLOR', B.TB_PASS_AOV0 + i) for i, a in enumerate(aovs(view_layer))]
    return out


def crypto_levels(view_layer): return (min(16, view_layer.pass_cryptomatte_depth) + 1) // 2  # one RGBA layer holds two id/coverage pairs
def aovs(view_layer): return [a for a in view_layer.aovs if a.is_valid]
def mask(passes): return sum(1 << i for i in {p.id for p in passes} if i < 32)


def cryptomatte_metadata(view_layer, objects, materials, assets):
    """Header fields of the Cryptomatte specification, (key, value) pairs. Each argument: iterable of names."""
    import json
    for (prop, n, _), names in zip(_CRYPTO, (objects, materials, assets)):
        if not getattr(view_layer, prop): continue
        full = f'{view_layer.name}.{n}'; base = f'cryptomatte/{murmur3(full):08x}'[:len('cryptomatte/') + 7]
        yield base + '/name', full; yield base + '/hash', 'MurmurHash3_32'; yield base + '/conversion', 'uint32_to_float32'
        yield base + '/manifest', json.dumps({k: f'{murmur3(k):08x}' for k in sorted(set(names))}, separators=(',', ':'), ensure_ascii=False)
