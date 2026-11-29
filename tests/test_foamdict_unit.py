import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))
import foamdict as fd  # noqa: E402

SRC = r'''/*--------------------------------*- C++ -*----------------------------------*\
  header comment
\*---------------------------------------------------------------------------*/
FoamFile
{
    version     2.0;
    format      ascii;
    class       dictionary;
    object      fvSchemes;
}
// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //

ddtSchemes
{
    default         steadyState;   // keep me
}

divSchemes
{
    default         none;
    div(phi,U)      bounded Gauss linearUpwind grad(U);
    turbulence      bounded Gauss limitedLinear 1;
    div(phi,k)      $turbulence;
    div((nuEff*dev2(T(grad(U))))) Gauss linear;
}

solvers
{
    "(U|k|epsilon)"
    {
        solver          smoothSolver;
        tolerance       1e-05;
    }
    pFinal
    {
        $p;
        relTol          0;
    }
}

features
(
    {
        file "motorBike.eMesh";
        level 6;
    }
);

regions
(
    boxToCell
    {
        box (0 0 -1) (0.1461 0.292 1);
        fieldValues ( volScalarFieldValue alpha.water 1 );
    }
);

functions
{
    #includeFunc streamlines
    #include "forceCoeffs"
}

internalField   nonuniform List<scalar> 3(1 2 3);
dims            [0 1 -1 0 0 0 0];

// ************************************************************************* //
'''


class T(unittest.TestCase):
    def setUp(self):
        self.d = fd.loads(SRC)

    def test_parse(self):
        self.assertEqual(self.d.errors, [])
        j = self.d.to_json()
        self.assertEqual(j["ddtSchemes"]["default"], "steadyState")
        self.assertEqual(j["divSchemes"]["div(phi,U)"], "bounded Gauss linearUpwind grad(U)")
        self.assertEqual(j["divSchemes"]["div((nuEff*dev2(T(grad(U)))))"], "Gauss linear")
        self.assertEqual(j["solvers"]['"(U|k|epsilon)"']["tolerance"], "1e-05")
        self.assertEqual(j["solvers"]["pFinal"]["$p"], "")
        self.assertEqual(j["features"][0]["file"], '"motorBike.eMesh"')
        self.assertEqual(j["regions"][0]["__name__"], "boxToCell")
        self.assertEqual(j["regions"][0]["box"], "(0 0 -1) (0.1461 0.292 1)")
        self.assertEqual(j["functions"]["#includeFunc"], "streamlines")
        self.assertEqual(j["functions"]["#include"], '"forceCoeffs"')
        self.assertEqual(j["dims"], "[0 1 -1 0 0 0 0]")
        self.assertEqual(self.d.header["object"], "fvSchemes")

    def test_set_existing_preserves_comments(self):
        self.d.set(["ddtSchemes", "default"], "Euler")
        self.assertIn("default         Euler;   // keep me", self.d.text)
        self.assertIn("header comment", self.d.text)

    def test_set_new_key(self):
        self.d.set(["divSchemes", "div(phi,epsilon)"], "$turbulence")
        self.assertEqual(self.d.get(["divSchemes", "div(phi,epsilon)"]), "$turbulence")
        self.assertIn("    div(phi,epsilon) $turbulence;", self.d.text)
        self.assertEqual(self.d.errors, [])

    def test_set_new_nested(self):
        self.d.set(["SIMPLE", "residualControl", "p"], "1e-3")
        self.assertEqual(self.d.get(["SIMPLE", "residualControl", "p"]), "1e-3")
        self.assertEqual(self.d.errors, [])
        # inserted before the footer banner
        self.assertTrue(self.d.text.rstrip().endswith("// ************************************************************************* //"))

    def test_set_dict(self):
        self.d.set(["solvers", "U"], {"solver": "PBiCGStab", "preconditioner": "DILU", "tolerance": "1e-6"})
        self.assertEqual(self.d.get(["solvers", "U", "preconditioner"]), "DILU")
        self.d.set(["solvers", "U"], {"solver": "smoothSolver"})
        self.assertEqual(self.d.get(["solvers", "U"]), {"solver": "smoothSolver"})
        self.assertEqual(self.d.errors, [])

    def test_delete_rename(self):
        self.d.delete(["divSchemes", "turbulence"])
        self.assertIsNone(self.d.get(["divSchemes", "turbulence"]))
        self.d.rename(["solvers", "pFinal"], "p_rghFinal")
        self.assertIsNotNone(self.d.get(["solvers", "p_rghFinal"]))
        self.assertEqual(self.d.errors, [])

    def test_list_items(self):
        self.d.set(["regions", "@boxToCell", "box"], "(0 0 0) (1 1 1)")
        self.assertEqual(self.d.get(["regions", 0, "box"]), "(0 0 0) (1 1 1)")
        self.d.set(["regions", "@sphereToCell"], {"centre": "(0 0 0)", "radius": "0.1"})
        self.assertEqual(self.d.get(["regions", 1])["__name__"], "sphereToCell")
        self.assertEqual(self.d.get(["regions", "@sphereToCell", "radius"]), "0.1")
        self.d.set(["features"], [{"file": '"a.eMesh"', "level": "3"}, {"file": '"b.eMesh"', "level": "4"}])
        self.assertEqual(len(self.d.get(["features"])), 2)
        self.d.apply([{"op": "append", "path": ["features"], "value": {"file": '"c.eMesh"', "level": "1"}}])
        self.assertEqual(self.d.get(["features", 2, "level"]), "1")
        self.assertEqual(self.d.errors, [])

    def test_big(self):
        j = self.d.to_json(big=5)
        self.assertIn("$big", j["internalField"])

    def test_boundary_file(self):
        txt = fd.new_file_text("boundary", "2\n(\n    inlet\n    {\n        type patch;\n        nFaces 10;\n        startFace 100;\n    }\n    walls\n    {\n        type wall;\n        inGroups 1(wall);\n        nFaces 20;\n        startFace 110;\n    }\n)", cls="polyBoundaryMesh")
        d = fd.loads(txt)
        self.assertEqual(d.errors, [])
        j = d.to_json()
        self.assertEqual(j["__list__"][1]["__name__"], "walls")
        d.set(["__list__", "@inlet", "type"], "wall")
        self.assertEqual(d.get(["__list__", "@inlet", "type"]), "wall")
        self.assertEqual(d.get(["__list__", "@walls", "inGroups"]), "1(wall)")

    def test_eval(self):
        d = fd.loads("a #eval{ $b / 5 };\nb ${../x};\nc 2(a b);\nvalue #eval\n{\n -9.81 * vector(0, 1, 0)\n};\n")
        self.assertEqual(d.errors, [])
        self.assertEqual(d.get(["c"]), "2(a b)")

    def test_new_file_roundtrip(self):
        content = {"application": "simpleFoam", "functions": {"forces": {"type": "forces", "libs": "(forces)", "patches": "(wall)"}},
                   "features": [{"file": '"x.eMesh"', "level": "2"}]}
        txt = fd.new_file_text("controlDict", content)
        d = fd.loads(txt)
        self.assertEqual(d.errors, [])
        self.assertEqual(d.to_json(), content)


if __name__ == "__main__":
    unittest.main()
