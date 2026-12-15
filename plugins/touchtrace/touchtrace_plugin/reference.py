"""Decode one explicitly chosen still image with ImageIO. No filenames are retained."""
from dataclasses import dataclass
import os
import stat

from Foundation import NSData
import Quartz as Q


MAX_FILE = 32*1024*1024
MAX_EDGE = 16384
MAX_AREA = 48_000_000
MAX_OUTPUT = 3408
PNG = b"\x89PNG\r\n\x1a\n"
JPEG = b"\xff\xd8\xff"


@dataclass(frozen=True)
class Image:
    pixels: object
    size: tuple
    label: str


DEMO = Image(None,(660,440),"灯塔练习")


def _read(path):
    try:
        fd = os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or not 1<=info.st_size<=MAX_FILE:
                raise ValueError("请选择不超过 32 MB 的本地图片。")
            with os.fdopen(fd,"rb",closefd=False) as f:
                data = f.read(MAX_FILE+1)
            if len(data)!=info.st_size:
                raise ValueError("图片在读取过程中发生变化，请重试。")
            return data
        finally:
            os.close(fd)
    except OSError:
        raise ValueError("无法读取图片，请选择可访问的本地 PNG 或 JPEG 文件。") from None


def decode(data):
    kind = ("public.png" if data.startswith(PNG) else
            "public.jpeg" if data.startswith(JPEG) else None)
    unsupported = "请使用完整的单张 PNG 或 JPEG 图片。"
    if (not kind or len(data)>MAX_FILE or
            (kind=="public.png" and not data.endswith(b"IEND\xaeB\x60\x82")) or
            (kind=="public.jpeg" and not data.rstrip(b"\0\r\n\t ").endswith(b"\xff\xd9"))):
        raise ValueError(unsupported)
    raw = NSData.dataWithBytes_length_(data,len(data))
    source = Q.CGImageSourceCreateWithData(raw,{Q.kCGImageSourceShouldCache:False})
    if (not source or Q.CGImageSourceGetType(source)!=kind or
            Q.CGImageSourceGetCount(source)!=1 or
            Q.CGImageSourceGetStatus(source)!=Q.kCGImageStatusComplete):
        raise ValueError(unsupported)
    props = Q.CGImageSourceCopyPropertiesAtIndex(source,0,None) or {}
    w,h = (int(props.get(k,0)) for k in (Q.kCGImagePropertyPixelWidth,Q.kCGImagePropertyPixelHeight))
    if min(w,h)<1 or max(w,h)>MAX_EDGE or w*h>MAX_AREA:
        raise ValueError("图片尺寸超限。请使用 4800 万像素以内、长边不超过 16384 像素的图片。")
    options = {Q.kCGImageSourceCreateThumbnailFromImageAlways:True,
               Q.kCGImageSourceCreateThumbnailWithTransform:True,
               Q.kCGImageSourceShouldCacheImmediately:True,
               Q.kCGImageSourceThumbnailMaxPixelSize:min(MAX_OUTPUT,max(w,h))}
    thumb = Q.CGImageSourceCreateThumbnailAtIndex(source,0,options)
    if not thumb or Q.CGImageSourceGetStatusAtIndex(source,0)!=Q.kCGImageStatusComplete:
        raise ValueError(unsupported)
    size = Q.CGImageGetWidth(thumb),Q.CGImageGetHeight(thumb)
    if min(size)<1 or max(size)>MAX_OUTPUT:
        raise ValueError(unsupported)
    return Image(thumb,size,"PNG 底图" if kind=="public.png" else "JPEG 底图")


def read(path):
    return decode(_read(path))
