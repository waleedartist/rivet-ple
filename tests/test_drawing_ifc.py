import base64
import io
from unittest import IsolatedAsyncioTestCase

from PIL import Image
from test_engine import make_run


class DrawingIfcTest(IsolatedAsyncioTestCase):
    def setUp(self):
        self.tools = make_run().tools
        buf = io.BytesIO()
        sheet = Image.new("RGBA", (1600, 1100))
        sheet.paste("black", (0, 0, 800, 1100))
        sheet.save(buf, "PNG")
        self.tools.session.read_file.return_value = buf.getvalue()

    async def test_crop_and_alpha(self):
        await self.tools.view("sheet.PNG", 1, "[0.5,0,1,1]")
        uri = self.tools.images[-1]["image_url"]["url"]
        with Image.open(io.BytesIO(base64.b64decode(uri.split(",")[1]))) as image:
            self.assertEqual(image.size, (800, 1100))
            self.assertEqual(image.getpixel((400, 550)), (255, 255, 255))
        self.tools.session.exec.assert_not_called()

    async def test_invalid_page_or_crop(self):
        for page, crop in [(2, "[0,0,1,1]"), (1, "[0,0,2,1]")]:
            with self.assertRaises(ValueError):
                await self.tools.view("sheet.png", page, crop)
        self.assertFalse(self.tools.images)

    async def test_binary_read(self):
        self.assertIn("view_page", await self.tools.dispatch("read_file", {"path":"a.png"}, True))

    async def test_ifc_worker_only(self):
        args = {"path":"example.py", "content":"raise RuntimeError('never execute here')"}
        await self.tools.dispatch("ifc_script", args, False)
        self.tools.session.write_file.assert_not_awaited()
        await self.tools.dispatch("ifc_script", args, True)
        path, source, append = self.tools.session.write_file.await_args.args
        self.assertEqual((path, append), ("example.py", False))
        self.assertIn("unit.add_si_unit", source)
        self.assertIn(args["content"], source)
        self.assertIn("model.write(sys.argv[1] if len(sys.argv) > 1", source)
        self.assertIn('with_name("model.ifc")', source)

    async def test_invalid_script_never_overwrites(self):
        with self.assertRaises(SyntaxError):
            await self.tools.dispatch("ifc_script", {"path":"example.py","content":"if ("}, True)
        self.tools.session.write_file.assert_not_awaited()
