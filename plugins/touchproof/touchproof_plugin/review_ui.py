"""Controller for paired annotations, draft recovery and cancellable export."""
import math

import AppKit as A
import objc

from . import _chrome as C
from . import art
from . import compare as D
from . import choose
from . import pair as P
from . import report
from . import review as Rv
from . import review_views as V


class Session:
    def __init__(self,identity):
        self.book = Rv.Book(identity)
        self.mode = P.PAIR
        self.sequence = None
        self.rubber = self.candidate = None
        self.pan = False


def _ask(c,title,detail,options):
    ticket = c.epoch
    previous,c.choosing = c.choosing,True
    try:
        result = C.alert(title,detail,options)
        if c.epoch==ticket and c.session and (not c.live or c.valid_dual()):
            return result
        return -1
    finally:
        c.choosing = previous


def replacing(c,clear=False):
    """Called only after any new source file has been successfully opened."""
    dirty = c.review and c.review.book.dirty and c.review.book.items
    if dirty or (clear and c.pending):
        if _ask(c,"丢弃未保存的校对单？","更换文件或清空会移除未保存的校对意见。可先取消并保存草稿。",
                ("取消","丢弃并继续"))!=1:
            return False
    c.review = None
    if clear:
        c.pending = None
    return True


def clear(c):
    """Drop every document and native editor. Park only unsaved structured data."""
    cancel(c)
    if c.review and c.review.book.dirty and c.review.book.items:
        c.pending = c.review.book.snapshot()
    c.reviewing = False
    c.review = None
    for view in ([c.view] if c.view else [])+[v for _,v in c.surfaces]:
        V.clear(view)


def _focus(c,zoom=True):
    s,state = c.session,c.review
    state.candidate = state.rubber = None
    state.pan = False
    row = state.book.current
    if row:
        # A sheet can record different page offsets and pages with no partner.
        order = state.sequence.locate(row.order) if state.sequence else row.order
        if s.order!=order:
            c.discard_filter()
            s.navigate(order)
        if zoom:
            s.camera = P.Camera.focus(row.area)
        s.marker = None


def enter(c):
    s = c.session
    if c.timer or not all(s.docs):
        return
    if not c.review:
        state = Session(Rv.key(s.docs))
        if c.pending:
            if c.live:
                c.note = "有未存校对单，请先结束双屏并选择是否恢复。"
                return
            if c.pending.identity==state.book.identity:
                answer = _ask(c,"恢复上次未存的校对单？",
                              f"当前两份稿件与上次一致。暂存 {len(c.pending.items)} 条，退出 App 后清除。",
                              ("取消","恢复校对单","丢弃后新建"))
                if answer not in (1,2):
                    return
                if answer==1:
                    state.book.restore(c.pending,saved=False)
            elif _ask(c,"暂存的校对单对应其他文件",
                      "如需找回，点取消后按原顺序打开那两份稿件。开始新校对单会丢弃未存意见。",
                      ("取消","丢弃后新建"))!=1:
                return
            c.pending = None
        c.review = state
    state = c.review
    state.mode = s.chosen
    state.sequence = s.order if s.order.rows else None
    state.rubber = state.candidate = None
    state.pan = False
    book = state.book
    if s.mode==P.DIFF and s.selected is not None and s.found:
        area = s.found.regions[s.selected]
        index = next((i for i,row in enumerate(book.items) if row.same(s.order,area)),None)
        book.select(index)
        if index is None:
            state.candidate = area
    elif not book.current or book.current.order.pages!=s.order.pages:
        book.select(next((i for i,row in enumerate(book.items) if row.order.pages==s.order.pages),None))
    s.chosen = P.PAIR
    s.marker = None
    c.reviewing = True


def finish_editing(c):
    for v in ([v for _,v in c.surfaces] if c.live else [c.view]):
        if v and v.comment is not None and v.comment.currentEditor():
            v.window().makeFirstResponder_(None)
    if c.review:
        c.review.book.typing = False


def leave(c):
    if not c.reviewing or c.review_job:
        return
    finish_editing(c)
    c.gesture = None
    c.reviewing = False
    if c.review.sequence and not c.session.order.rows:
        c.session.navigate(c.review.sequence)
        c.note = "该意见属于其他配对，已回到进入校对单时的内容配页。"
    c.review.sequence = None
    c.session.chosen = c.review.mode
    c.review.rubber = c.review.candidate = None
    if c.session.mode==P.DIFF:
        c.compare()


def note(c,field):
    if (not c.reviewing or c.review_job or c.choosing or c.placing or field.isHidden() or
            not field.isEnabled() or not c.presenting(field.superview())):
        return
    if c.live and not c.valid_dual():
        c.hide()
        return
    view = c.surfaces[1][1] if c.live else c.view
    if field!=view.comment:
        return
    editor = field.currentEditor()
    if editor and editor.hasMarkedText():
        return  # never commit an incomplete IME composition
    book = c.review.book
    if not book.current:
        return
    value = str(editor.string() if editor else field.stringValue())
    try:
        book.update(note=value)
        c.note = ""
    except ValueError as error:
        c.note = str(error)
        if editor:
            editor.setString_(book.current.note)
        field.setStringValue_(book.current.note)
    field.setToolTip_(book.current.note or None)
    c.redraw()


def pointer(c,view,phase,p,clicks):
    s,state = c.session,c.review
    if phase=="down":
        finish_editing(c)
        c.gesture = state.rubber = None
        hit = art.locate(s,view.role,view.bounds().size,p)
        if not hit:
            return
        vp = hit[0]
        point = P.local(s.camera.frame(vp),p)
        c.note = ""
        if clicks==2:
            s.camera = P.Camera() if s.camera.zoom>=P.LEVELS[-1] else P.Camera.at(s.camera.level(),point)
            c.refresh()
            return
        c.gesture = view,p,vp,s.camera,point
        return
    if not c.gesture or c.gesture[0]!=view:
        return
    _,start,vp,camera,first = c.gesture
    x,y,w,h = vp
    pos = P.clamp(p[0],x,x+w),P.clamp(p[1],y,y+h)
    corner = P.local(camera.frame(vp),pos)
    if state.pan and camera.zoom>1:
        s.camera = camera.move((pos[0]-start[0])/w,(pos[1]-start[1])/h)
    else:
        state.rubber = Rv.rectangle(first,corner)
    if phase!="up":
        c.redraw()
        return
    book = state.book
    if math.dist(start,pos)<4:
        i = book.at(s.order,first)
        book.select(i)
        if i is not None:
            state.candidate = None
    elif state.rubber and abs(start[0]-pos[0])>=5 and abs(start[1]-pos[1])>=5:
        try:
            book.insert(s.order,state.rubber)
            state.candidate = None
        except ValueError as error:
            c.note = str(error)
    elif state.rubber:
        c.note = "请拉出更大的框"
    c.gesture = state.rubber = None
    c.refresh()


def cancel(c):
    if c.review_timer:
        c.review_timer.invalidate()
        c.review_timer = None
    job,c.review_job = c.review_job,None
    if job:
        try:
            job.cancel()
        except OSError:
            c.note = "临时文件清理失败"


def begin_job(c,job):
    c.review_job = job
    c.review_timer = A.NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
        .025,c,"reviewFrame:",None,True)
    A.NSRunLoop.mainRunLoop().addTimer_forMode_(c.review_timer,A.NSRunLoopCommonModes)


def gather(c):
    if c.live:
        return
    if c.review.sequence and not c.session.order.rows:
        c.note = "该意见属于其他配对。请先返回内容配页，再收集差异。"
        return
    name = D.LEVELS[c.session.sensitivity][0]
    option = _ask(c,"收集哪些差异？",
        "使用「"+name+"」灵敏度和当前配页。跳过缺页或比例不一致的页面。"
        "每页最多收录 96 处，每单最多 100 条。核对数量后再决定是否加入。",
        ("取消","当前页","全稿"))
    if option in (1,2):
        try:
            begin_job(c,Rv.Batch(c.session,c.review.book,option==2))
        except Exception:
            cancel(c)
            c.note = "无法开始收集"


def _confirm(c,batch):
    # A modal confirmation runs a nested event loop. Disable the timer first.
    c.review_timer.invalidate()
    c.review_timer = None
    count = len(batch.pending)
    answer = _ask(c,f"加入 {count} 条待确认记录？" if count else "没有可新增的记录",
                  batch.explain(),("取消","加入校对单") if count else ("好",))
    if count and answer==1 and c.review_job is batch and c.reviewing:
        batch.commit(c.review.book)
        _focus(c)
        c.note = f"已加入 {count} 条，可撤销"
    cancel(c)


def progress(c,timer):
    if not c.review_job or not timer or timer!=c.review_timer or not c.reviewing:
        return
    collecting = isinstance(c.review_job,Rv.Batch)
    try:
        if c.live or not c.win.isVisible():
            c.hide()
            return
        with objc.autorelease_pool():
            done = c.review_job.step()
        if done and collecting:
            _confirm(c,c.review_job)
        elif done:
            cancel(c)
            c.note = "已导出 PDF"
    except Exception:
        cancel(c)
        c.note = "未收集，校对单未变" if collecting else "导出失败，未替换文件"
    c.refresh()


def file_action(c,key):
    if c.live:
        return
    ticket = c.epoch
    s,book = c.session,c.review.book
    c.choosing = True
    try:
        path = choose.review_file(key)
        if not path or ticket!=c.epoch or c.session is not s or not c.reviewing or c.live:
            return
        if key=="rload":
            data = Rv.read(path,book.identity)
            if book.dirty and book.items:
                if _ask(c,"替换校对单？","当前意见尚未保存。载入后可以撤销。",("取消","载入"))!=1:
                    return
            book.restore(data)
            _focus(c)
        elif key=="rsave":
            report.save_draft(path,s.docs,book.snapshot())
            book.saved = book.items
            c.note = "已保存校对草稿"
        elif key=="rpdf":
            begin_job(c,report.Export(path,s.docs,book.snapshot()))
    except (OSError,ValueError,RuntimeError) as error:
        cancel(c)
        if c.epoch==ticket:
            c.note = "未能读写所选文件"
            detail = str(error) if isinstance(error,ValueError) else "请检查文件是否可访问或尝试另存。"
            _ask(c,"未能完成校对单操作",detail,("好",))
    finally:
        c.choosing = False


def action(c,key):
    if key=="book":
        enter(c)
        return
    if not c.reviewing:
        return
    if c.review_job:
        if key in ("rcollect","rpdf"):
            cancel(c)
            c.note = "已取消收集" if key=="rcollect" else "已取消导出"
        return
    state,s = c.review,c.session
    book = state.book
    finish_editing(c)
    state.rubber = None
    if key in ("rload","rsave","rpdf"):
        file_action(c,key)
    elif key=="rcollect":
        gather(c)
    elif key=="rback":
        leave(c)
    elif key=="rstart":
        c.start()
    elif key=="rend":
        c.end()
    elif key in ("rprev","rnext","rtodo"):
        book.move(-1 if key=="rprev" else 1,key=="rtodo")
        _focus(c)
    elif key=="rspot":
        if state.candidate:
            try:
                book.insert(s.order,state.candidate)
                state.candidate = None
            except ValueError as e:
                c.note = str(e)
        else:
            state.pan = not state.pan
            if state.pan and s.camera.zoom==1:
                s.camera = P.Camera.at(2.,s.camera.center)
    elif key=="rdelete":
        book.delete()
        _focus(c)
    elif key.startswith("rstatus"):
        book.update(status=int(key[-1]))
    elif key in ("rundo","rredo"):
        if book.undo(redo=key=="rredo"):
            _focus(c,zoom=False)
    elif key in ("rpageup","rpagedown"):
        c.change_pages(c.nearby(1 if key=="rpagedown" else -1))
        state.candidate = None
        state.pan = False
        book.select(None)
    elif key=="rhome":
        state.pan = False
        s.camera = P.Camera()
    elif key in ("rplus","rminus"):
        s.camera = s.camera.scale(s.camera.level(key=="rplus"))
        if s.camera.zoom==1.:
            state.pan = False
