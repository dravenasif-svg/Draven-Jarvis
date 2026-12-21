//! The heavy small jobs of Jarvis: the first look at microphone sound, clap detection,
//! and searching files. Python calls it through ctypes (engine.py), which has the same functions as a fallback.
//! No crates are needed. Every function catches panics, so an error here cannot take Jarvis down.
use std::collections::VecDeque;
use std::ffi::c_char;
use std::fs;
use std::io::Read;
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Condvar, Mutex};

pub const VERSION: u32 = 3;

#[no_mangle]
pub extern "C" fn je_version() -> u32 {
    VERSION
}

unsafe fn pcm<'a>(p: *const i16, n: usize) -> &'a [i16] {
    if p.is_null() || n == 0 { &[] } else { std::slice::from_raw_parts(p, n) }
}

// --- microphone gate and claps ---------------------------------------------------------------------------------

const BLOCK: usize = 80; // 5 ms at 16 kHz

/// Follows the room noise and says when it is worth listening; finds sharp, short claps.
pub struct Ear {
    floor: f32,
    hold: i32,
    prev: f32,       // last sample, for the difference signal
    prev_hf: f32,    // energy of the block before
    prev2_hf: f32,
    clap: Option<Hit>,
    clock: u64,      // blocks since the start
    claps: VecDeque<u64>,
    busy: u64,       // last block that was loud without being a clap
}

struct Hit { at: u64, peak: f32, left: u32, tail: f32 }

/// loud: how far above the room noise counts as sound. sharp: how sudden a clap has to be (ratio of energies).
#[repr(C)]
pub struct Heard { pub open: i32, pub claps: i32, pub level: f32, pub floor: f32 }

#[no_mangle]
pub extern "C" fn je_ear_new(floor: f32) -> *mut Ear {
    Box::into_raw(Box::new(Ear { floor: floor.max(4.0), hold: 0, prev: 0.0, prev_hf: 1.0, prev2_hf: 1.0, clap: None,
        clock: 0, claps: VecDeque::new(), busy: 0 }))
}

/// # Safety
/// `e` must come from je_ear_new and not be used afterwards.
#[no_mangle]
pub unsafe extern "C" fn je_ear_free(e: *mut Ear) {
    if !e.is_null() { drop(Box::from_raw(e)); }
}

/// # Safety
/// `e` from je_ear_new, `p` points at `n` samples, `out` at a Heard.
#[no_mangle]
pub unsafe extern "C" fn je_ear_feed(e: *mut Ear, p: *const i16, n: usize, loud: f32, sharp: f32, out: *mut Heard) -> i32 {
    if e.is_null() || out.is_null() { return -1; }
    let (ear, x) = (&mut *e, pcm(p, n));
    match catch_unwind(AssertUnwindSafe(|| ear.feed(x, loud, sharp))) {
        Ok(h) => { *out = h; 0 }
        Err(_) => -1,
    }
}

impl Ear {
    fn feed(&mut self, x: &[i16], loud: f32, sharp: f32) -> Heard {
        let mut top = 0f32;
        let mut sum = 0f32;
        let mut pairs = 0;
        for b in x.chunks(BLOCK) {
            let (mut e, mut hf) = (0f32, 0f32);
            for &s in b {
                let s = s as f32;
                let d = s - self.prev;
                self.prev = s;
                e += s * s;
                hf += d * d;
            }
            let n = b.len() as f32;
            let (rms, hf) = ((e / n).sqrt(), hf / n + 1.0);
            top = top.max(rms);
            sum += rms;
            self.clock += 1;
            pairs += self.clap(rms, hf, e / n + 1.0, sharp) as i32;
        }
        let blocks = x.len().div_ceil(BLOCK).max(1) as f32;
        let level = sum / blocks;
        // Down quickly, up slowly: speech hardly raises it, a fan that starts does within half a minute.
        let k = if level < self.floor { 0.25 } else { 0.004 };
        self.floor = (self.floor + (level - self.floor) * k).max(4.0);
        if top > self.floor * loud + 6.0 { self.hold = 18 } else if self.hold > 0 { self.hold -= 1 }
        Heard { open: (self.hold > 0) as i32, claps: pairs, level, floor: self.floor }
    }

    /// True when the second of two claps has just ended.
    fn clap(&mut self, rms: f32, hf: f32, all: f32, sharp: f32) -> bool {
        let mut done = false;
        if let Some(h) = self.clap.as_mut() {
            h.left -= 1;
            h.peak = if self.clock - h.at <= 2 { h.peak.max(hf) } else { h.peak };
            if (h.left as i32) < 6 { h.tail = h.tail.max(hf) } // 70 to 100 ms after the hit it has to be over
            if h.left == 0 {
                let ok = h.tail < h.peak * 0.12;
                let at = h.at;
                self.clap = None;
                if ok { done = self.pair(at) } else { self.busy = self.clock; self.claps.clear() }
            }
        } else {
            let before = self.prev2_hf.max(20.0);
            // Sudden, clearly above the room, and bright: a voice or a bass note has little of its energy up high.
            if hf > before * sharp && rms > self.floor * 6.0 + 250.0 && hf > all * 0.35 {
                self.clap = Some(Hit { at: self.clock, peak: hf, left: 20, tail: 0.0 });
            }
        }
        self.prev2_hf = self.prev_hf;
        self.prev_hf = hf;
        done
    }

    fn pair(&mut self, at: u64) -> bool {
        while self.claps.front().is_some_and(|&c| at - c > 180) { self.claps.pop_front(); }
        let gap = self.claps.back().map(|&c| at - c);
        self.claps.push_back(at);
        // 0.13 to 0.8 s apart, and only two: applause and hammering have more
        match gap {
            Some(g) if (26..=160).contains(&g) && self.claps.len() == 2 => true,
            _ => false,
        }
    }
}


// --- files -----------------------------------------------------------------------------------------------------

const SKIP: [&str; 9] = ["node_modules", ".git", "__pycache__", ".venv", "venv", "appdata", "$recycle.bin", ".cache", "target"];
const TEXT: [&str; 27] = ["txt", "md", "csv", "tsv", "json", "html", "css", "js", "ts", "tsx", "py", "xml", "yml", "yaml", "ini",
    "cfg", "log", "srt", "bat", "ps1", "rs", "c", "cpp", "h", "java", "lua", "toml"];

struct Walk { todo: Mutex<(Vec<PathBuf>, usize)>, more: Condvar, found: Mutex<Vec<String>>, n: AtomicUsize, max: usize }

fn walk(root: &Path, max: usize, each: impl Fn(&Path, &str, bool, &Walk) + Sync) -> Vec<String> {
    let w = Walk { todo: Mutex::new((vec![root.to_path_buf()], 0)), more: Condvar::new(), found: Mutex::new(vec![]),
        n: AtomicUsize::new(0), max };
    let threads = std::thread::available_parallelism().map_or(2, |n| n.get().min(6));
    std::thread::scope(|s| {
        for _ in 0..threads {
            s.spawn(|| loop {
                let dir = {
                    let mut t = w.todo.lock().unwrap();
                    loop {
                        if w.n.load(Ordering::Relaxed) >= w.max { w.more.notify_all(); return; }
                        if let Some(d) = t.0.pop() { t.1 += 1; break d; }
                        if t.1 == 0 { w.more.notify_all(); return; }
                        t = w.more.wait(t).unwrap();
                    }
                };
                let mut dirs = vec![];
                if let Ok(items) = fs::read_dir(&dir) {
                    for it in items.flatten() {
                        if w.n.load(Ordering::Relaxed) >= w.max { break; }
                        let Ok(kind) = it.file_type() else { continue };
                        if kind.is_symlink() { continue; }
                        let name = it.file_name().to_string_lossy().to_lowercase();
                        if kind.is_dir() && SKIP.contains(&name.as_str()) { continue; }
                        each(&it.path(), &name, kind.is_dir(), &w);
                        if kind.is_dir() { dirs.push(it.path()); }
                    }
                }
                let mut t = w.todo.lock().unwrap();
                t.0.extend(dirs);
                t.1 -= 1;
                w.more.notify_all();
            });
        }
    });
    w.found.into_inner().unwrap()
}

fn give(w: &Walk, line: String) {
    if w.n.fetch_add(1, Ordering::Relaxed) < w.max { w.found.lock().unwrap().push(line); }
}

unsafe fn text<'a>(p: *const c_char) -> &'a str {
    std::ffi::CStr::from_ptr(p).to_str().unwrap_or("")
}

/// Copies as much as fits, cut at a line end. Returns the number of bytes, or -1.
unsafe fn answer(lines: Vec<String>, out: *mut u8, cap: usize) -> isize {
    let mut n = 0;
    for l in lines {
        if n + l.len() + 1 > cap { break; }
        std::ptr::copy_nonoverlapping(l.as_ptr(), out.add(n), l.len());
        *out.add(n + l.len()) = b'\n';
        n += l.len() + 1;
    }
    n as isize
}

/// # Safety
/// Three zero-ended UTF-8 strings and `out` with room for `cap` bytes. One path per line.
#[no_mangle]
pub unsafe extern "C" fn je_find(root: *const c_char, name: *const c_char, ext: *const c_char, max: usize, out: *mut u8, cap: usize) -> isize {
    let (root, name, ext) = (text(root), text(name).to_lowercase(), text(ext).to_lowercase());
    let r = catch_unwind(AssertUnwindSafe(|| walk(Path::new(root), max, |p, low, dir, w| {
        if low.contains(&name) && (ext.is_empty() || (!dir && low.ends_with(&ext))) { give(w, p.to_string_lossy().into_owned()); }
    })));
    r.map_or(-1, |l| answer(l, out, cap))
}

/// Searches inside text files up to 4 MB. One "path<TAB>line number<TAB>line" per line, at most 3 per file.
/// # Safety
/// As je_find.
#[no_mangle]
pub unsafe extern "C" fn je_grep(root: *const c_char, what: *const c_char, ext: *const c_char, max: usize, out: *mut u8, cap: usize) -> isize {
    let (root, what, ext) = (text(root), text(what).to_lowercase(), text(ext).to_lowercase());
    let r = catch_unwind(AssertUnwindSafe(|| walk(Path::new(root), max, |p, low, dir, w| {
        let kind = low.rsplit_once('.').map_or("", |x| x.1);
        if dir || !(if ext.is_empty() { TEXT.contains(&kind) } else { low.ends_with(&ext) }) { return; }
        let Ok(mut f) = fs::File::open(p) else { return };
        if f.metadata().map_or(true, |m| m.len() > 4 << 20) { return; }
        let mut raw = vec![];
        if f.read_to_end(&mut raw).is_err() { return; }
        let body = String::from_utf8_lossy(&raw);
        let hits = body.lines().enumerate().filter(|(_, l)| l.to_lowercase().contains(&what)).take(3);
        for (i, l) in hits {
            let l: String = l.trim().chars().take(160).map(|c| if c == '\t' { ' ' } else { c }).collect();
            give(w, format!("{}\t{}\t{}", p.to_string_lossy(), i + 1, l));
        }
    })));
    r.map_or(-1, |l| answer(l, out, cap))
}
