#!/usr/bin/env python
# -*- coding: utf-8 -*-
import ctypes
import importlib
import os
import sys
import types
import unittest
from unittest.mock import MagicMock


def _f32(value):
    return ctypes.c_float(value).value


def _make_box2d_stub():
    """Create a minimal Box2D stub for environments without compiled _Box2D."""
    box2d = types.ModuleType('Box2D')

    class b2Vec2:
        def __init__(self, x=0.0, y=0.0):
            if y == 0.0 and hasattr(x, '__iter__'):
                x, y = x
            self.x = _f32(float(x))
            self.y = _f32(float(y))

        def copy(self):
            return b2Vec2(self.x, self.y)

        def __add__(self, other):
            return b2Vec2(_f32(self.x + _f32(other[0])), _f32(self.y + _f32(other[1])))

        def __mul__(self, scalar):
            s = _f32(scalar)
            return b2Vec2(_f32(self.x * s), _f32(self.y * s))

        def __rmul__(self, scalar):
            s = _f32(scalar)
            return b2Vec2(_f32(self.x * s), _f32(self.y * s))

        def __getitem__(self, idx):
            if idx == 0:
                return self.x
            if idx == 1:
                return self.y
            raise IndexError('Index must be in (0,1)')

        def __len__(self):
            return 2

        def __iter__(self):
            return iter((self.x, self.y))

    class b2Color:
        def __init__(self, r=0.0, g=0.0, b=0.0):
            self.r = r
            self.g = g
            self.b = b

    class _Base:
        def __init__(self, *args, **kwargs):
            pass

    box2d.b2Vec2 = b2Vec2
    box2d.b2Color = b2Color
    box2d.b2World = MagicMock
    box2d.b2AABB = _Base
    box2d.b2CircleShape = _Base
    box2d.b2ContactListener = _Base
    box2d.b2DestructionListener = _Base
    box2d.b2DrawExtended = _Base
    box2d.b2Fixture = _Base
    box2d.b2FixtureDef = _Base
    box2d.b2Joint = _Base
    box2d.b2QueryCallback = _Base
    box2d.b2Random = lambda a, b: a
    box2d.b2GetPointStates = lambda old_m, new_m: ((), ())
    box2d.b2_nullState = 0
    box2d.b2_addState = 1
    box2d.b2_persistState = 2
    box2d.b2_dynamicBody = 2
    box2d.b2_epsilon = 1.1920928955078125e-07
    return box2d


def _load_framework_module():
    """Import Box2D.examples.framework, stubbing native/GUI modules if absent."""
    saved_modules = dict(sys.modules)
    saved_argv = sys.argv
    box2d_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    examples_dir = os.path.join(box2d_dir, 'examples')
    try:
        try:
            import Box2D  # noqa: F401
            box2d_mod = sys.modules['Box2D']
            if not hasattr(box2d_mod, 'b2World'):
                raise ImportError('Box2D C++ extension is not available')
        except ImportError:
            sys.modules.pop('Box2D', None)
            box2d_mod = _make_box2d_stub()
            sys.modules['Box2D'] = box2d_mod

        # Ensure settings can be imported under pytest CLI arguments.
        sys.argv = ['pytest']
        if 'Box2D.examples' not in sys.modules:
            examples_pkg = types.ModuleType('Box2D.examples')
            examples_pkg.__path__ = [examples_dir]
            sys.modules['Box2D.examples'] = examples_pkg
            box2d_mod.examples = examples_pkg
        else:
            examples_pkg = sys.modules['Box2D.examples']

        # Stub pygame backend so importing framework does not require pygame/display.
        backends_pkg = types.ModuleType('Box2D.examples.backends')
        pygame_fw = types.ModuleType(
            'Box2D.examples.backends.pygame_framework'
        )
        pygame_fw.PygameFramework = object
        backends_pkg.pygame_framework = pygame_fw
        examples_pkg.backends = backends_pkg
        sys.modules['Box2D.examples.backends'] = backends_pkg
        sys.modules['Box2D.examples.backends.pygame_framework'] = pygame_fw

        fw = importlib.import_module('Box2D.examples.framework')
        return fw, box2d_mod
    finally:
        sys.argv = saved_argv
        for name in list(sys.modules):
            if name not in saved_modules:
                del sys.modules[name]
        for name, mod in saved_modules.items():
            sys.modules[name] = mod


class _FakeRenderer:
    """Minimal renderer mimicking b2DrawExtended screen conversion."""

    def __init__(
        self,
        zoom=10.0,
        screen_height=480.0,
        flip_y=True,
        with_axis_scale=True,
    ):
        self.zoom = zoom
        self.screen_height = screen_height
        self.flip_y = flip_y
        if with_axis_scale:
            self.axisScale = 10.0
        self.segments = []
        self.flags = {}

    def to_screen(self, point):
        x = int(_f32(_f32(point[0]) * _f32(self.zoom)))
        y = int(_f32(_f32(point[1]) * _f32(self.zoom)))
        if self.flip_y:
            y = int(self.screen_height) - y
        return (x, y)

    def StartDraw(self):
        pass

    def EndDraw(self):
        pass

    def DrawSegment(self, p1, p2, color):
        self.segments.append((tuple(p1), tuple(p2), color))

    def DrawPoint(self, p, size, color):
        pass


class _FakeSettings:
    hz = 60.0
    pause = False
    singleStep = False
    drawShapes = True
    drawJoints = True
    drawAABBs = False
    drawPairs = False
    drawCOMs = False
    enableWarmStarting = True
    enableContinuous = True
    enableSubStepping = False
    velocityIterations = 8
    positionIterations = 3
    drawContactPoints = False
    drawContactNormals = True
    maxContactPoints = 100
    drawFPS = False
    drawStats = False
    pointSize = 2.5


class TestFrameworkContactNormals(unittest.TestCase):
    def setUp(self):
        self.fw, self.box2d = _load_framework_module()
        self.test = self.fw.FrameworkBase()
        self.test.world.contactListener = None
        self.test.world.destructionListener = None
        self.test.world = MagicMock()
        self.test.settings = _FakeSettings()
        self.test.renderer = _FakeRenderer()

    def test_presolve_skips_unused_manifold_points(self):
        orig_get_point_states = self.fw.b2GetPointStates
        try:
            self.fw.b2GetPointStates = lambda old_m, new_m: (
                (self.box2d.b2_nullState, self.box2d.b2_nullState),
                (self.box2d.b2_addState, self.box2d.b2_nullState),
            )
            contact = MagicMock()
            contact.manifold.pointCount = 1
            contact.worldManifold.points = ((1.0, 4.0), (0.0, 0.0))
            contact.worldManifold.normal = self.box2d.b2Vec2(0.6, 0.8)

            self.test.PreSolve(contact, MagicMock())

            self.assertEqual(len(self.test.points), 1)
            self.assertEqual(self.test.points[0]['position'], (1.0, 4.0))
        finally:
            self.fw.b2GetPointStates = orig_get_point_states

    def test_draw_contact_normals_respects_flip_y_and_skips_null_state(self):
        renderer = _FakeRenderer(zoom=10.0, screen_height=480.0, flip_y=True)
        self.test.renderer = renderer
        normal = self.box2d.b2Vec2(0.6, 0.8)

        def populate_points(*args, **kwargs):
            self.test.points = [
                {
                    'fixtureA': None,
                    'fixtureB': None,
                    'position': (1.0, 4.0),
                    'normal': normal,
                    'state': self.box2d.b2_addState,
                },
                {
                    'fixtureA': None,
                    'fixtureB': None,
                    'position': (0.0, 0.0),
                    'normal': normal,
                    'state': self.box2d.b2_nullState,
                },
            ]

        self.test.world.Step.side_effect = populate_points
        self.test.Step(self.test.settings)

        self.assertEqual(len(renderer.segments), 1)
        p1, p2, _ = renderer.segments[0]
        self.assertEqual(p1, renderer.to_screen((1.0, 4.0)))
        dx = p2[0] - p1[0]
        dy = p2[1] - p1[1]
        self.assertGreater(dx, 0)
        # World +Y points upward, so with flipY=True screen Y must decrease.
        self.assertLess(dy, 0)
        self.assertAlmostEqual(dy / dx, -0.8 / 0.6, places=2)

    def test_draw_contact_normals_angle_matches_world_normal_with_flip_y(self):
        renderer = _FakeRenderer(zoom=10.0, screen_height=480.0, flip_y=True)
        self.test.renderer = renderer
        normal = self.box2d.b2Vec2(0.6, 0.8)

        def populate_points(*args, **kwargs):
            self.test.points = [
                {
                    'fixtureA': None,
                    'fixtureB': None,
                    'position': (1.0, 4.0),
                    'normal': normal,
                    'state': self.box2d.b2_addState,
                }
            ]

        self.test.world.Step.side_effect = populate_points
        self.test.Step(self.test.settings)

        self.assertEqual(len(renderer.segments), 1)
        p1, p2, _ = renderer.segments[0]
        self.assertEqual(p1, renderer.to_screen((1.0, 4.0)))
        self.assertEqual(p2, renderer.to_screen((1.6, 4.8)))
        dx = p2[0] - p1[0]
        dy = p2[1] - p1[1]
        self.assertGreater(dx, 0)
        self.assertLess(dy, 0)

    def test_draw_contact_normals_works_without_axis_scale_attribute(self):
        renderer = _FakeRenderer(
            zoom=1.0, screen_height=480.0, flip_y=False, with_axis_scale=False
        )
        self.test.renderer = renderer
        normal = self.box2d.b2Vec2(0.0, 1.0)

        def populate_points(*args, **kwargs):
            self.test.points = [
                {
                    'fixtureA': None,
                    'fixtureB': None,
                    'position': (2.0, 3.0),
                    'normal': normal,
                    'state': self.box2d.b2_persistState,
                }
            ]

        self.test.world.Step.side_effect = populate_points
        self.test.Step(self.test.settings)

        self.assertEqual(len(renderer.segments), 1)
        p1, p2, _ = renderer.segments[0]
        self.assertEqual(p1, (2, 3))
        self.assertEqual(p2[0] - p1[0], 0)
        self.assertGreater(p2[1] - p1[1], 0)


if __name__ == '__main__':
    unittest.main()
