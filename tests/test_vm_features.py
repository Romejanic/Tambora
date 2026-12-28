"""CPU checks for material specialization. Run with python tests/test_vm_features.py."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'addon' / 'tambora'))
import vm


def compile_closure(op, mode=0, slots=(), linked=False):
    program = vm.Program()
    b = vm.Builder(program)
    args = [(0.,) * n for n in vm.OPS[op].args]
    for slot in slots:
        args[slot] = b.emit('CONST1', args=((.25,),)) if linked else (.25,)
    b.emit(op, mode, args, region=b.root)
    b.generate()
    return program.families


class FeatureMask(unittest.TestCase):
    def test_plain(self):
        for op in ('CL_DIFFUSE', 'CL_GLOSSY', 'CL_GLASS', 'CL_PRINCIPLED', 'CL_TRANSPARENT'):
            mask = compile_closure(op)
            self.assertEqual(mask, vm.VF['FEATURES_KNOWN'] | vm.OPS[op].family)
        self.assertEqual(vm.compile_material(None).families >> 16, 0)

    def test_closure_features(self):
        union = 0
        for op, mode, name in (
            ('CL_METALLIC', 0, 'METAL'), ('CL_METALLIC', 4, 'METAL'),
            ('CL_TOON', 0, 'TOON_VELVET'), ('CL_SHEEN', 1, 'TOON_VELVET'),
            ('CL_SHEEN', 0, 'SHEEN'), ('CL_HAIR', 0, 'HAIR'), ('CL_HAIR_PRINCIPLED', 0, 'HAIR'),
        ):
            mask = compile_closure(op, mode)
            self.assertEqual(mask >> 16, vm.BF[name])
            union |= mask
        mask = compile_closure('CL_PRINCIPLED', slots=(5, 13, 27))
        self.assertEqual((union | mask) >> 16, vm.BF['ALL'])

    def test_optional_inputs(self):
        for op, slot, name in (
            ('CL_PRINCIPLED', 1, 'METAL'), ('CL_PRINCIPLED', 5, 'ROUGH_DIFFUSE'),
            ('CL_PRINCIPLED', 13, 'ANISOTROPY'), ('CL_PRINCIPLED', 22, 'SHEEN'),
            ('CL_PRINCIPLED', 27, 'FILM'), ('CL_DIFFUSE', 1, 'ROUGH_DIFFUSE'),
            ('CL_GLOSSY', 2, 'ANISOTROPY'), ('CL_GLASS', 2, 'ANISOTROPY'),
            ('CL_GLASS', 7, 'FILM'), ('CL_METALLIC', 3, 'ANISOTROPY'), ('CL_METALLIC', 7, 'FILM'),
        ):
            for linked in (False, True):
                with self.subTest(op=op, slot=slot, linked=linked):
                    mask = compile_closure(op, slots=(slot,), linked=linked)
                    self.assertEqual(mask, compile_closure(op) | (vm.BF[name] << 16))


def compile_noise(dims=3, kind=1, normalize=True, color=True, distortion=0.):
    program = vm.Program()
    b = vm.Builder(program)
    dist = (distortion,) if distortion is not None else b.emit('CONST1', args=((.25,),))
    mode = (dims - 1) | kind << 2 | normalize << 5 | color << 6
    args = ((1., 2., 3.), (.2,), (5.,), (2.5,), (.65,), (2.2,), (.1,), (.2,), dist)
    noise = b.emit('TEX_NOISE', mode, args)
    b.emit('OUT3', args=(vm.Ref(noise.ins, 1 if color else 0, 3 if color else 1),), region=b.root)
    b.generate()
    return program.families


class NoiseFeatures(unittest.TestCase):
    def test_modes(self):
        plain = vm.VF['FEATURES_KNOWN'] | vm.VF['NOISE']
        for dims in range(1, 5):
            for kind in range(len(vm.NOISE_TYPES)):
                for normalize in (False, True):
                    for color in (False, True):
                        mask = compile_noise(dims, kind, normalize, color)
                        basic = dims == 3 and vm.NOISE_TYPES[kind] == 'FBM' and normalize
                        self.assertEqual(mask, plain if basic else plain | vm.VF['GENERAL_NOISE'])

    def test_distortion_and_mixed_programs(self):
        for dist in (.01, -.01, None):
            mixed = compile_noise() | compile_noise(distortion=dist)
            self.assertTrue(mixed & vm.VF['GENERAL_NOISE'])


if __name__ == '__main__':
    unittest.main()
