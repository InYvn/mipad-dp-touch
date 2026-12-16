/* Use the same figures for inline reading, the desktop preview and full-size inspection. */
(() => {
  'use strict';
  const nav = document.querySelector('.chapter-nav');
  const manual = document.querySelector('.manual');
  const viewer = manual.querySelector('.viewer');
  const chapters = Array.from(nav.querySelectorAll('.chapter-links a'), link => {
    const section = document.getElementById(link.hash.slice(1));
    return { link, section, figure: section.querySelector('figure') };
  });
  const wide = matchMedia('(min-width: 851px) and (min-height: 430px)');
  let current;
  let pending;

  function sync() {
    pending = false;
    const top = nav.getBoundingClientRect().bottom;
    const guide = top + Math.min(200, (innerHeight - top) * .34);
    let next = chapters[0];
    for (const chapter of chapters) {
      if (chapter.section.getBoundingClientRect().top <= guide) next = chapter;
    }
    if (manual.getBoundingClientRect().bottom < guide) next = null;
    if (next === current) return;
    current = next;
    for (const { link, figure } of chapters) {
      if (link === current?.link) link.setAttribute('aria-current', 'location');
      else link.removeAttribute('aria-current');
      figure.hidden = !viewer.hidden && figure !== (current || chapters.at(-1)).figure;
    }
  }

  function schedule() {
    if (!pending) {
      pending = true;
      requestAnimationFrame(sync);
    }
  }

  function arrange(paired = wide.matches) {
    viewer.hidden = !paired;
    manual.classList.toggle('paired', paired);
    for (const { section, figure } of chapters) {
      if (paired) viewer.append(figure);
      else section.querySelector('header').after(figure);
    }
    current = undefined;
    sync();
  }

  arrange();
  wide.addEventListener('change', () => {
    // Moving the figures changes the document height substantially on rotation.
    const keep = scrollY > 0 && current;
    arrange();
    if (keep) keep.section.scrollIntoView({ block: 'start' });
  });
  window.addEventListener('scroll', schedule, { passive: true });
  window.addEventListener('resize', schedule);
  window.addEventListener('pageshow', schedule);
  window.addEventListener('beforeprint', () => arrange(false));
  window.addEventListener('afterprint', () => arrange());
  manual.addEventListener('toggle', schedule, true);

  const scheme = matchMedia('(prefers-color-scheme: dark)');
  const selector = nav.querySelector('.preview-theme');
  const buttons = selector.querySelectorAll('button');
  const alternate = document.querySelector('.view-link');
  const original = alternate.href;
  let choice;
  function setTheme() {
    const dark = choice ? choice === 'dark' : scheme.matches;
    for (const button of buttons) {
      button.setAttribute('aria-pressed', String((button.dataset.theme === 'dark') === dark));
    }
    for (const { figure } of chapters) {
      const source = figure.querySelector('source');
      source.media = dark ? 'all' : 'not all';
      figure.querySelector('.shot').href = dark ? source.srcset : figure.querySelector('img').src;
    }
    alternate.href = dark ? alternate.dataset.dark : original;
  }
  for (const button of buttons) {
    button.addEventListener('click', () => {
      choice = button.dataset.theme;
      setTheme();
    });
  }
  scheme.addEventListener('change', setTheme);
  setTheme();
  selector.hidden = false;

  // Keep original file links available when dialogs are unsupported or a new tab is requested.
  const dialog = document.querySelector('.loupe');
  if (!dialog.showModal) return;
  const frame = dialog.querySelector('.loupe-body');
  let returnTo;
  dialog.addEventListener('close', () => {
    if (returnTo != null) window.scrollTo(0, returnTo);
    schedule();
  });
  const image = frame.querySelector('img');
  const scale = dialog.querySelector('.loupe-scale');
  function zoom(actual, x = .6, y = .45) {
    frame.classList.toggle('actual', actual);
    scale.textContent = actual ? '适合窗口' : '查看原始大小';
    if (actual) {
      frame.scrollLeft = image.clientWidth * x - frame.clientWidth / 2;
      frame.scrollTop = image.clientHeight * y - frame.clientHeight / 2;
    }
  }
  manual.addEventListener('click', event => {
    const link = event.target.closest('.shot, .view-link');
    if (!link || event.metaKey || event.shiftKey || event.ctrlKey || event.altKey) return;
    event.preventDefault();
    const title = link.querySelector('.shot-caption')?.firstChild.textContent || '专业笔模式';
    dialog.querySelector('.loupe-bar span').textContent = title;
    image.alt = link.querySelector('img')?.alt || '专业笔模式接管后，导航手势暂停';
    image.src = link.href;
    zoom(false);
    returnTo = scrollY;
    dialog.showModal();
  });
  scale.addEventListener('click', () => zoom(!frame.classList.contains('actual')));
  image.addEventListener('click', event => {
    zoom(!frame.classList.contains('actual'), event.offsetX / image.clientWidth, event.offsetY / image.clientHeight);
  });
  dialog.querySelector('.loupe-close').addEventListener('click', () => dialog.close());
  frame.addEventListener('click', event => {
    if (event.target === frame) dialog.close();
  });
})();
