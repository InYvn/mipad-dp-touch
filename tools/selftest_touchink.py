"""Synthetic pressure, drawing, editing and rendering, without opening a panel."""
import math
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import Mock, patch
from preview_test_support import plugin


def setUpModule():
    global mod, I, P
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    mod = plugin("touchink", tmp.name)
    I, P = mod.I, mod.Paint


SIZE = (800,600)


def stroke(board, tool, start, end):
    pen = I.Pen()
    pen.select(tool)
    board.begin(pen,SIZE,start,.18,0.)
    board.move(end,.9,.2)
    board.end()


class InkTest(unittest.TestCase):
    def setUp(self):
        self.board = I.Board()
        self.pen = I.Pen()

    def test_sparse_eraser_remove_intersections_and_undo_entire_drag(self):
        b = self.board
        for x in (110,210,310,410):
            stroke(b,"pen",(x,50),(x,550))
        saved = b.strokes
        stroke(b,"erase",(70,250),(370,250))
        self.assertEqual(b.strokes, saved[-1:])
        b.edit("undo")
        self.assertEqual(b.strokes, saved)
        b.edit("redo")
        self.assertEqual(b.strokes, saved[-1:])
        b.edit("clear")
        self.assertFalse(b.strokes)
        b.edit("undo")
        self.assertEqual(b.strokes, saved[-1:])
        stroke(b,"marker",(0,60),(700,330))
        b.edit("redo")
        self.assertEqual(len(b.strokes), 2)

    def test_erase_outlines_not_interiors_and_dots(self):
        for shape in ("box","ellipse"):
            b = I.Board()
            stroke(b,shape,(100,100),(700,500))
            stroke(b,"erase",(400,300),(460,300))
            self.assertEqual(len(b.strokes),1)
            stroke(b,"erase",(60,290),(160,310))
            self.assertFalse(b.strokes)
        b = self.board
        b.begin(self.pen,SIZE,(120,120),.3,0.)
        b.end()
        self.assertEqual(len(b.strokes[0].points),1)
        stroke(b,"erase",(120,120),(120,120))
        self.assertFalse(b.strokes)

    def test_bounds_limits_and_cancel_do_not_damage_history(self):
        b, p = self.board, self.pen
        b.begin(p, SIZE, (-1,11), None, 0.)
        self.assertIsNone(b.tool)
        b.begin(p, SIZE, (12,25), None, 0.)
        b.move((float("nan"),1), None, .1)
        self.assertEqual(len(b.points),1)
        b.move((1010,-3), None,.2)
        self.assertEqual(b.points[-1],(1.,0.,.60))
        b.cancel()
        self.assertFalse(b.strokes)
        with patch.object(I,"POINT_LIMIT",8):
            for _ in range(12):
                stroke(b, "pen", (8,9), (111,183))
            self.assertEqual(len(b.strokes),4)
            self.assertTrue(b.notice)
            b.edit("clear")
            stroke(b, "pen", (8,9), (120,190))
            b.edit("undo")
            b.edit("undo")
            self.assertEqual(len(b.strokes),4)
        for i in range(50):
            stroke(b, "pen", (i, 25), (70,65))
        self.assertLessEqual(len(b.past), I.HISTORY)

    def test_transient_tools_do_not_appear_in_export(self):
        b,p = self.board, self.pen
        stroke(b,"pen",(7,8),(630,471))
        original = P.png(b,SIZE,1)
        for tool in ("spot","laser","erase","marker","line"):
            p.select(tool)
            b.begin(p,SIZE,(170,170),None,1.)
            b.move((385,311),None,1.1)
            self.assertEqual(P.png(b,SIZE,1),original)
            if tool in ("spot","laser"):
                b.end()
                self.assertEqual(P.png(b,SIZE,1),original)
                if tool == "laser":
                    self.assertTrue(b.age(1.2))
                    self.assertFalse(b.age(2.))
            b.cancel()

    def test_png_alpha_scale_and_pressure(self):
        b,p = self.board,self.pen
        b.begin(p,SIZE,(80,120),.08,0)
        b.move((720,120),.08,.2)
        b.end()
        b.begin(p,SIZE,(80,370),1.,.3)
        b.move((720,370),1.,.4)
        b.end()
        stroke(b, "marker", (40,240),(740,240))
        data = P.png(b,SIZE)
        self.assertEqual(data[:8],b"\x89PNG\r\n\x1a\n")
        rep = P.A.NSBitmapImageRep.imageRepWithData_(data)
        self.assertEqual((rep.pixelsWide(),rep.pixelsHigh()),(1600,1200))
        def alpha(y):
            return rep.colorAtX_y_(500, round(1200-2*y)).alphaComponent()
        self.assertEqual(alpha(590),0)
        self.assertAlmostEqual(alpha(240),.34,delta=.02)
        self.assertGreater(alpha(372),.95)
        self.assertLess(alpha(122),.05)
        self.assertGreater(alpha(120),.95)

    def test_stationary_pressure_only_broadens_active_pen_contact(self):
        b,p = self.board,self.pen
        self.assertFalse(b.stationary(.75))
        b.begin(p,SIZE,(200,110),None,0.)
        self.assertFalse(b.stationary(1.))
        b.begin(p,SIZE,(200,110),.12,0.)
        self.assertTrue(b.stationary(.82))
        for value in (.3,None,float("nan"),2):
            self.assertFalse(b.stationary(value))
        self.assertEqual(b.draft.points,((.25,110/600,.82),))
        b.end()
        self.assertFalse(b.stationary(1.))
        self.assertEqual(len(b.strokes),1)

    def test_render_all_shapes_and_held_effects(self):
        b,p=self.board,self.pen
        for i,key in enumerate(I.SHAPES):
            stroke(b,key,(50,110*i+10),(610,110*i+90))
        q=P.Q
        ctx=q.CGBitmapContextCreate(None,800,600,8,3200,q.CGColorSpaceCreateDeviceRGB(),
                                    q.kCGImageAlphaPremultipliedLast)
        r=P.Renderer()
        for key in ("erase","laser","spot","pen"):
            p.select(key)
            b.begin(p,SIZE,(83,82),None,1.)
            b.move((489,384),.65,1.05)
            r.draw(ctx,b,(0,0,800,600), now=1.1)
            b.cancel()
        self.assertEqual(len(r.cache),len(I.SHAPES))
        r.draw(ctx,b,(17,30,600,450), live=False)
        self.assertEqual(r.size,(600,450))

    def test_retina_cache_undo_and_eraser_match_fresh_repaint(self):
        q = P.Q
        b = self.board
        for i in range(94):
            x = 12+29*(i%26)
            y = 22+140*(i//26)
            stroke(b,"arrow" if i%5==0 else "pen",(x,y),(x+20,y+95))
        stroke(b,"marker",(10,80),(740,80))
        stroke(b,"ellipse",(120,24),(208,119))
        def pixels(renderer,scale=1.35):
            w,h = int(800*scale),int(600*scale)
            raw = bytearray(w*h*4)
            ctx = q.CGBitmapContextCreate(raw,w,h,8,w*4,q.CGColorSpaceCreateWithName(q.kCGColorSpaceSRGB),
                                          q.kCGImageAlphaPremultipliedLast)
            q.CGContextScaleCTM(ctx,scale,scale)
            renderer.draw(ctx,b,(0,0,*SIZE))
            q.CGContextFlush(ctx)
            return raw
        cached = P.Renderer()
        first = pixels(cached)
        initial = cached._image
        self.assertIsNotNone(initial)
        self.assertEqual(first,pixels(cached))
        self.assertIs(initial,cached._image)
        stroke(b,"pen",(170,67),(207,132))
        self.assertTrue(pixels(cached)==pixels(P.Renderer()))
        b.edit("undo")
        self.assertTrue(pixels(cached)==first)
        b.edit("redo")
        self.assertTrue(pixels(cached)==pixels(P.Renderer()))
        b.remaining = b.strokes[:5]+b.strokes[6:]
        moving = pixels(cached)
        self.assertTrue(cached._partial)
        full = pixels(P.Renderer())
        self.assertLessEqual(max(abs(x-y) for x,y in zip(moving,full)),2)
        b.end()
        self.assertTrue(pixels(cached)==pixels(P.Renderer()))
        self.assertFalse(cached._partial)
        for key in ("undo","redo"):
            b.edit(key)
            self.assertTrue(pixels(cached)==pixels(P.Renderer()))
        self.assertTrue(pixels(cached,2)==pixels(P.Renderer(),2))
        b.edit("clear")
        self.assertFalse(any(pixels(cached)))
        self.assertIsNone(cached._image)

    def test_grid_supports_portrait_desktops(self):
        for w in range(560,2001,7):
            (width,height), frames=mod.T.grid(mod.V.KEYS,w)
            self.assertLessEqual(width,w)
            self.assertEqual(len(frames),len(mod.V.KEYS))
            for x,y,b,h in frames.values():
                self.assertTrue(x>=0 and y>=0 and x+b<=width and y+h<=height and b>=38)
        with self.assertRaises(ValueError):
            mod.T.grid(mod.V.KEYS,280)

    def test_atomic_file_export(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/"ink.png"
            path.write_bytes(b"old")
            with patch.object(P.os, "replace", side_effect=OSError):
                with self.assertRaises(OSError):
                    P.write_file(path,b"test")
            self.assertEqual(path.read_bytes(),b"old")
            self.assertEqual(list(path.parent.iterdir()),[path])
            P.write_file(path,b"new")
            self.assertEqual(path.read_bytes(),b"new")


class AnnotationPages(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name)/"review.mdpink"
        self.book = mod.B.Pages()

    def test_independent_histories_insert_duplicate_remove_and_bounds(self):
        book = self.book
        self.assertFalse(book.edited or book.dirty)
        stroke(book.board,"pen",(30,80),(220,120))
        first = book.board
        first_marks = first.strokes
        book.insert(copy=True)
        self.assertIs(book.board.strokes,first_marks)
        self.assertFalse(book.board.past)
        second = book.board
        second.edit("clear")
        self.assertIs(first.strokes,first_marks)
        book.select(0)
        book.insert()
        self.assertFalse(book.board.strokes)
        book.select(2)
        self.assertIs(book.board,second)
        self.assertTrue(book.may_edit("undo"))
        second.edit("undo")
        self.assertIs(second.strokes,first_marks)
        book.remove()
        self.assertEqual(book.index,1)
        book.remove()
        self.assertIs(book.board,first)
        with self.assertRaises(ValueError):
            book.remove()
        for key in (-1,True,1,.5):
            with self.assertRaises(ValueError):
                book.select(key)
        while len(book)<mod.B.LIMIT:
            book.insert()
        with self.assertRaises(ValueError):
            book.insert()
        self.assertEqual((len(book),book.index),(24,23))

    def test_single_legacy_and_multiple_pages_round_trip_without_any_background(self):
        book = self.book
        stroke(book.board,"marker",(5,6),(140,21))
        surface = mod.T.Draft.overlay(SIZE)
        self.assertEqual(book.encode(SIZE),mod.T.Draft.encode(surface,book.boards))
        book.save(self.file,SIZE)
        book = mod.B.Pages.load(self.file,(1600,1200))
        self.assertFalse(book.dirty)
        self.assertEqual(len(book.board.strokes),1)
        for i in range(23):
            book.insert()
            if i%3:
                stroke(book.board,"arrow",(i*4,90),(30,42))
        book.select(4)
        self.assertTrue(book.dirty and book.marked and not book.board.strokes)
        book.save(self.file,SIZE)
        data = self.file.read_bytes()
        self.assertNotIn(b"review",data)
        self.assertNotIn(b"PNG",data)
        self.assertNotIn(b"%PDF",data)
        self.assertFalse(book.dirty)
        result = mod.B.Pages.load(self.file,(1200,900))
        self.assertEqual(result.index,4)
        self.assertEqual([len(b.strokes) for b in result.boards],[len(b.strokes) for b in book.boards])
        self.assertFalse(any(b.past or b.future for b in result.boards))
        self.assertFalse(result.dirty)
        self.assertEqual(result.encode(SIZE),data)
        with self.assertRaises(ValueError):
            mod.T.Draft.load(self.file,surface)
        with self.assertRaises(ValueError):
            mod.B.Pages.load(self.file,(600,800))
        result.select(0)
        result.board.edit("clear")
        self.assertTrue(result.dirty)
        result.board.edit("undo")
        self.assertFalse(result.dirty)

    def test_reject_corrupt_wrong_surface_and_oversized_files_before_replacement(self):
        draft = mod.T.Draft
        book = self.book
        stroke(book.board,"line",(33,95),(241,356))
        book.insert()
        data = book.encode(SIZE)
        old = book.snapshot()
        for bad in (data[:-1],data+b"\n",data[:-8]+b"bad",data.replace(b"line",b"evil"),
                    draft.encode(("board",2,"TouchStage.notes.v1."+64*"a"),book.boards),
                    draft.encode(("board",2,"rwgw"),book.boards),
                    draft.encode(("board",2,mod.B.PREFIX+"1333333.2"),book.boards),
                    draft.encode(("board",25,mod.B.PREFIX+"1333333.0"),[I.Board() for _ in range(25)]),
                    draft.encode(draft.document(b"any PDF",2),book.boards)):
            self.file.write_bytes(bad)
            with self.assertRaises(ValueError):
                mod.B.Pages.load(self.file,SIZE)
        with patch.object(draft,"MAX_BYTES",8):
            with self.assertRaises(ValueError):
                mod.B.Pages.load(self.file,SIZE)
        self.assertEqual(old,book.snapshot())
        self.assertTrue(book.dirty)

    def test_external_changes_and_failed_commit_preserve_original_and_dirtiness(self):
        book = self.book
        stroke(book.board,"box",(20,70),(184,150))
        book.insert()
        book.save(self.file,SIZE)
        saved = self.file.read_bytes()
        stroke(book.board,"pen",(200,300),(305,320))
        with patch.object(P.os,"replace",side_effect=OSError):
            with self.assertRaises(OSError):
                book.save(self.file,SIZE)
        self.assertEqual(self.file.read_bytes(),saved)
        self.assertTrue(book.dirty)
        link = self.file.with_name("alias.mdpink")
        link.symlink_to(self.file)
        with self.assertRaises(ValueError):
            book.save(link,SIZE)
        with self.assertRaises(ValueError):
            mod.B.Pages.load(link,SIZE)
        self.file.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            book.save(self.file,SIZE)
        self.assertEqual(self.file.read_bytes(),b"changed")
        self.assertTrue(book.dirty)

    def test_total_point_budget_guards_new_strokes_duplicates_and_undo(self):
        book = self.book
        stroke(book.board,"line",(30,110),(300,12))
        book.insert()
        with patch.object(mod.T.Draft,"MAX_POINTS",4):
            book.begin(I.Pen(),SIZE,(1,1),.5,0.)
            self.assertEqual(book.board.room,2)
            book.board.move((48,3),.75,.1)
            book.board.end()
            self.assertEqual(len(book.board.strokes[0].points),2)
            book.begin(I.Pen(),SIZE,(49,4),.65,.2)
            self.assertIsNone(book.board.tool)
            with self.assertRaises(ValueError):
                book.insert(copy=True)
            book.board.edit("clear")
            book.select(0)
            stroke(book.board,"line",(12,45),(170,23))
            book.select(1)
            self.assertFalse(book.may_edit("undo"))
            self.assertIn("已满",book.board.notice)
            self.assertEqual(len(book),2)

    def test_transparent_set_preserves_order_zero_ink_and_snapshot(self):
        import zipfile
        book = self.book
        stroke(book.board,"marker",(28,45),(255,82))
        book.insert()
        book.insert()
        stroke(book.board,"arrow",(77,128),(176,258))
        result = self.file.with_suffix(".zip")
        images = mod.B.Images(book,(320,240),result)
        original = [P.png(board,(320,240)) for board in book.boards]
        book.board.edit("clear")
        for _ in range(2):
            self.assertFalse(images.step())
            self.assertFalse(result.exists())
        self.assertTrue(images.step())
        with zipfile.ZipFile(result) as z:
            self.assertEqual(z.namelist(),["page-01.png","page-02.png","page-03.png"])
            for name,expected in zip(z.namelist(),original):
                got = z.read(name)
                self.assertEqual(got,expected)
                bitmap = P.A.NSBitmapImageRep.imageRepWithData_(got)
                self.assertEqual((bitmap.pixelsWide(),bitmap.pixelsHigh()),(640,480))
                self.assertEqual(bitmap.colorAtX_y_(3,3).alphaComponent(),0)
            self.assertTrue(all((i.date_time[0],i.comment)==(1980,b"") for i in z.infolist()))
        self.assertTrue(book.dirty)
        images.cancel()
        self.assertTrue(result.exists())

    def test_batch_export_cancel_short_write_stale_target_and_memory_cap(self):
        book = self.book
        stroke(book.board,"box",(20,70),(184,150))
        book.insert(copy=True)
        result = self.file.with_suffix(".zip")
        result.write_bytes(b"existing")
        for cause in ("cancel","writer","changed","size","commit"):
            job = mod.B.Images(book,(144,96),result)
            self.assertFalse(job.step())
            if cause=="cancel":
                job.cancel()
            elif cause=="writer":
                with patch.object(P,"png",side_effect=OSError):
                    with self.assertRaises(OSError):
                        job.step()
            elif cause=="size":
                with patch.object(mod.B.Images,"MAX_BYTES",10):
                    with self.assertRaises(ValueError):
                        job.step()
            elif cause=="commit":
                with patch.object(P.os,"replace",side_effect=OSError):
                    with self.assertRaises(OSError):
                        job.step()
            else:
                result.write_bytes(b"new")
                with self.assertRaises(ValueError):
                    job.step()
                self.assertEqual(result.read_bytes(),b"new")
                result.write_bytes(b"existing")
            job.cancel()
            self.assertEqual(result.read_bytes(),b"existing")
            self.assertEqual(list(result.parent.iterdir()),[result])
            self.assertTrue(job.stream.closed and book.dirty)
        with self.assertRaises(ValueError):
            mod.B.Images(book,SIZE,self.file)


    def test_thumbnail_layout_fits_narrow_screens_and_last_group(self):
        for w in (358,366,436,525,644,645,720,840,868,1200,2500):
            for count in (1,2,5,6,7,18,23,24):
                for anchor in range(count):
                    (width,height),frames,title,start,capacity = mod.V.page_layout(w,count,anchor)
                    self.assertTrue(start<=anchor<start+capacity and width<=w)
                    parts = [*frames.values(),title]
                    for i,(x,y,b,h) in enumerate(parts):
                        self.assertTrue(x>=0 and y>=0 and x+b<=width and y+h<=height and min(b,h)>=36)
                        for a,c,u,v in parts[:i]:
                            self.assertFalse(a<x+b and x<a+u and c<y+h and y<c+v,
                                             (w,count,(a,c,u,v),(x,y,b,h)))


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.b = I.Board()
        stroke(self.b,"pen",(80,80),(280,200))
        stroke(self.b,"box",(400,270),(610,490))
        stroke(self.b,"marker",(480,55),(680,55))
        self.original = self.b.strokes
        self.sel = mod.T.Edit.Selection()
        self.act("select")

    def act(self,key):
        self.sel.action(key,self.b,SIZE)

    def drag(self,start,end):
        self.sel.pointer("begin",start,SIZE)
        self.sel.pointer("move",end,SIZE)
        self.sel.pointer("end",end,SIZE)

    def test_containment_both_directions_tap_empty_and_topmost(self):
        self.drag((722,240),(60,43))
        self.assertEqual(self.sel.marks,(self.original[0],self.original[2]))
        self.act("selNone")
        self.drag((60,55),(261,250))
        self.assertFalse(self.sel.marks)
        self.drag((400,330),(402,330))
        self.assertEqual(self.sel.marks,(self.original[1],))
        self.act("selNone")
        self.drag((556,358),(556,358))
        self.assertFalse(self.sel.marks)
        stroke(self.b,"line",(400,250),(400,420))
        self.sel.sync(self.b)
        self.drag((400,330),(401,329))
        self.assertEqual(self.sel.marks,(self.b.strokes[-1],))

    def test_only_release_commits_one_undo_and_preserves_pressure(self):
        self.drag((65,62),(301,214))
        self.sel.pointer("begin",(116,120),SIZE)
        self.sel.pointer("move",(216,220),SIZE)
        self.assertIs(self.b.strokes,self.original)
        self.sel.abort()
        self.sel.pointer("end",(216,220),SIZE)
        self.assertIs(self.b.strokes,self.original)
        self.drag((116,120),(216,220))
        shifted = self.b.strokes
        self.assertEqual(shifted[1:],self.original[1:])
        for (x,y,p),(u,v,q) in zip(shifted[0].points,self.original[0].points):
            self.assertAlmostEqual(x-u,100/800)
            self.assertAlmostEqual(y-v,100/600)
            self.assertEqual(p,q)
        self.b.edit("undo")
        self.sel.sync(self.b)
        self.assertIs(self.b.strokes,self.original)
        self.assertFalse(self.sel.marks)
        self.b.edit("redo")
        self.assertIs(self.b.strokes,shifted)

    def test_transforms_are_bounded_and_serializable(self):
        self.act("selAll")
        for pt in ((-800,-900),(1952,1101),(0,980)):
            minx,miny,maxx,maxy = mod.T.Edit.bounds(self.sel.marks,SIZE)
            self.drag(((minx+maxx)/2,(miny+maxy)/2),pt)
            for key in ("selShrink","selGrow","selGrow"):
                self.act(key)
                self.assertTrue(all(0<=x<=1 and 0<=y<=1 for s in self.b.strokes for x,y,_ in s.points))
        for _ in range(75):
            self.act("selShrink")
        self.assertIn("最小",self.sel.hint)
        for _ in range(75):
            self.act("selGrow")
        self.assertIn("最大",self.sel.hint)
        surface = mod.T.Draft.overlay(SIZE)
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp)/"moved.mdpink"
            file.write_bytes(mod.T.Draft.encode(surface,[self.b]))
            incoming = mod.T.Draft.load(file,surface)[0]
            self.assertEqual(len(incoming.strokes),3)
        self.act("selDelete")
        self.assertFalse(self.b.strokes or self.sel.marks)
        self.b.edit("undo")
        self.assertEqual(len(self.b.strokes),3)

    def test_stale_selection_resize_or_page_switch_cannot_move_marks(self):
        self.act("selAll")
        self.sel.pointer("begin",(120,90),SIZE)
        self.sel.pointer("end",(210,240),(790,600))
        self.assertIs(self.b.strokes,self.original)
        self.sel.pointer("begin",(120,90),SIZE)
        self.sel.pointer("move",(math.nan,0),SIZE)
        self.assertIsNone(self.sel.origin)
        self.b.edit("undo")
        self.act("selDelete")
        self.assertEqual(len(self.b.strokes),2)
        self.sel.sync(I.Board())
        self.assertFalse(self.sel.active)

    def test_clipped_png_has_no_other_ink_effects_or_background(self):
        self.drag((67,76),(300,240))
        self.b.begin(I.Pen(),SIZE,(350,108),None,0)
        data = mod.T.Edit.cutout(self.sel.marks,SIZE)
        rep = P.A.NSBitmapImageRep.imageRepWithData_(data)
        self.assertGreater(rep.pixelsWide(),600)
        self.assertLess(rep.pixelsWide(),920)
        self.assertLess(rep.pixelsHigh(),600)
        for x in (0,rep.pixelsWide()-1):
            for y in (0,rep.pixelsHigh()-1):
                self.assertEqual(rep.colorAtX_y_(x,y).alphaComponent(),0.)
        mid = rep.colorAtX_y_(rep.pixelsWide()//2,rep.pixelsHigh()//2)
        self.assertGreater(mid.alphaComponent(),.8)
        self.assertGreater(mid.redComponent(),.8)
        with self.assertRaises(ValueError):
            mod.T.Edit.cutout((),SIZE)

    def test_large_drag_reuses_layers_until_release_without_changing_final_pixels(self):
        q = P.Q
        b = self.b
        for i in range(105):
            x = 110+i*3
            stroke(b,"pen",(x,112),(x+20,312))
        original = b.strokes
        renderer = P.Renderer()
        def pixels(engine,*,drag=False):
            raw = bytearray(800*600*4)
            ctx = q.CGBitmapContextCreate(raw,800,600,8,800*4,
                    q.CGColorSpaceCreateWithName(q.kCGColorSpaceSRGB),q.kCGImageAlphaPremultipliedLast)
            engine.draw(ctx,b,(0,0,*SIZE))
            if drag:
                self.sel.draw(ctx,engine,(0,0,*SIZE))
            q.CGContextFlush(ctx)
            return raw
        fixed = pixels(renderer)
        image = renderer._image
        for all_marks in (True,False):
            self.act("selNone")
            if all_marks:
                self.act("selAll")
            else:
                self.drag((105,103),(465,355))
                self.assertEqual(len(self.sel.marks),105)
            self.sel.pointer("begin",(162,164),SIZE)
            self.sel.pointer("move",(203,231),SIZE)
            self.assertTrue(pixels(renderer,drag=True)!=fixed)
            layer = self.sel.preview._image
            self.assertEqual(layer is None,all_marks)
            self.sel.pointer("move",(220,260),SIZE)
            pixels(renderer,drag=True)
            self.assertIs(layer,self.sel.preview._image)
            self.assertIs(image,renderer._image)
            self.assertIs(original,b.strokes)
            self.sel.abort()
            self.assertIsNone(self.sel.preview)
            self.assertTrue(pixels(renderer)==fixed)
        self.drag((192,180),(243,237))
        self.assertIsNot(b.strokes,original)
        self.assertTrue(pixels(renderer)==pixels(P.Renderer()))

    def test_copy_only_explicit_and_uses_local_png_without_readback(self):
        self.act("selAll")
        with patch.object(mod.T.Edit,"publish") as send:
            self.act("selGrow")
            self.act("selShrink")
            send.assert_not_called()
            self.act("selCopy")
            send.assert_called_once()
            data = send.call_args.args[0]
            send.side_effect = OSError("mock")
            self.act("selCopy")
            self.assertIn("无法",self.sel.hint)
        board = Mock()
        mod.T.Edit.publish(data,pasteboard=board)
        self.assertEqual([call[0] for call in board.mock_calls],
                         ["prepareForNewContentsWithOptions_","writeObjects_"])
        board.prepareForNewContentsWithOptions_.assert_called_once_with(P.A.NSPasteboardContentsCurrentHostOnly)
        item = board.writeObjects_.call_args.args[0][0]
        self.assertEqual(list(item.types()),[P.A.NSPasteboardTypePNG])
        self.assertEqual(bytes(item.dataForType_(P.A.NSPasteboardTypePNG)),data)
        board.reset_mock()
        with self.assertRaises(ValueError):
            mod.T.Edit.publish(b"",pasteboard=board)
        self.assertFalse(board.mock_calls)


if __name__ == "__main__":
    unittest.main()
