/* Only enhance controls with working static fallbacks. No network libraries. */
(() => {
  'use strict';
  const $ = (query, root = document) => root.querySelector(query);
  const $$ = (query, root = document) => Array.from(root.querySelectorAll(query));
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');

  const nav = $('.nav');
  const menu = $('.menu-button');
  function showMenu(open) {
    menu.setAttribute('aria-expanded', String(open));
    menu.setAttribute('aria-label', open ? '收起导航' : '展开导航');
  }
  nav.classList.add('menu-active');
  menu.addEventListener('click', () => showMenu(menu.getAttribute('aria-expanded') !== 'true'));
  document.addEventListener('click', event => {
    if (!nav.contains(event.target) || event.target.closest('a')) showMenu(false);
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && menu.getAttribute('aria-expanded') === 'true') {
      showMenu(false);
      menu.focus();
    }
  });
  nav.addEventListener('focusout', event => {
    if (event.relatedTarget && !nav.contains(event.relatedTarget)) showMenu(false);
  });
  matchMedia('(max-width: 800px)').addEventListener('change', () => showMenu(false));

  // Play each example once in view. Replays are explicit, including in reduced motion mode.
  const demos = $$('.gesture');
  const play = demo => {
    demo.classList.remove('moving');
    void demo.offsetWidth;
    demo.classList.add('moving');
  };
  const observer = demos.length && 'IntersectionObserver' in window
    ? new IntersectionObserver(entries => {
        for (const entry of entries) {
          if (!entry.isIntersecting || reduced.matches) continue;
          play(entry.target);
          observer.unobserve(entry.target);
        }
      }, { threshold: .34 })
    : null;
  for (const demo of demos) {
    const button = $('.replay', demo);
    button.hidden = false;
    button.addEventListener('click', () => {
      observer?.unobserve(demo);
      play(demo);
    });
    observer?.observe(demo);
  }
  reduced.addEventListener('change', () => {
    if (reduced.matches) demos.forEach(demo => demo.classList.remove('moving'));
  });

  // The tab targets are also deep links and readable sections without JavaScript.
  const groups = $$('[data-switch]').map(group => {
    const list = $('.choices', group);
    const tabs = $$('.pick', list);
    const panels = tabs.map(tab => document.getElementById(tab.hash.slice(1)));
    const select = index => {
      tabs.forEach((tab, i) => {
        const active = i === index;
        tab.setAttribute('aria-selected', String(active));
        tab.tabIndex = active ? 0 : -1;
        panels[i].hidden = !active;
        if (!active) $('video', panels[i])?.pause();
      });
      // Keep a shared tab URL current without scrolling or adding history entries.
      if (location.hash && tabs.some(tab => tab.hash === location.hash) && location.hash !== tabs[index].hash) {
        history.replaceState(history.state, '', tabs[index].hash);
      }
    };
    list.setAttribute('role', 'tablist');
    tabs.forEach((tab, i) => {
      tab.id = 'open-' + panels[i].id;
      tab.setAttribute('role', 'tab');
      tab.setAttribute('aria-controls', panels[i].id);
      panels[i].setAttribute('role', 'tabpanel');
      panels[i].setAttribute('aria-labelledby', tab.id);
      panels[i].tabIndex = 0;
      tab.addEventListener('click', event => {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        select(i);
      });
      tab.addEventListener('keydown', event => {
        const next = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1, ' ': i };
        if (!(event.key in next)) return;
        event.preventDefault();
        const index = (next[event.key] + tabs.length) % tabs.length;
        select(index);
        tabs[index].focus({ preventScroll: true });
      });
    });
    select(Math.max(0, tabs.findIndex(tab => tab.hash === location.hash)));
    group.classList.add('switched');
    return { panels, select, group };
  });
  function followLink() {
    const target = document.getElementById(location.hash.slice(1));
    if (!target) return;
    let scrollTarget;
    for (const { panels, select, group } of groups) {
      const i = panels.indexOf(target);
      if (i !== -1) {
        select(i);
        scrollTarget = group;
      }
    }
    const detail = target.closest('details');
    if (detail) {
      detail.open = true;
      scrollTarget = target;
    }
    if (scrollTarget) requestAnimationFrame(() => scrollTarget.scrollIntoView({ behavior: 'instant' }));
  }
  window.addEventListener('hashchange', followLink);
  if (location.hash) window.addEventListener('load', followLink, { once: true });

  function pauseDemos(except) {
    for (const player of $$('.clip video')) if (player !== except) player.pause();
  }
  const clipWatcher = 'IntersectionObserver' in window
    ? new IntersectionObserver(entries => {
        for (const entry of entries) if (!entry.isIntersecting) entry.target.pause();
      }) : null;
  for (const clip of $$('.clip')) {
    const video = $('video', clip);
    const button = $('.clip-play', clip);
    const label = button.getAttribute('aria-label');
    const mark = playing => {
      clip.classList.toggle('playing', playing);
      button.setAttribute('aria-label', playing ? '暂停片段' : label);
    };
    async function toggle(event) {
      if (video.error) return;
      event.preventDefault();
      pauseDemos(video);
      if (!video.paused) return video.pause();
      if (!video.hasAttribute('src')) video.src = video.dataset.src;
      try { await video.play(); }
      catch (error) {
        if (error.name !== 'AbortError') {
          video.controls = true;
          button.hidden = true;
        }
      }
    }
    video.addEventListener('play', () => mark(true));
    video.addEventListener('pause', () => mark(false));
    video.addEventListener('click', event => { if (!video.controls) toggle(event); });
    button.addEventListener('click', toggle);
    clipWatcher?.observe(video);
  }

  // Native dialogs own focus trapping, Escape and focus return.
  function closeFromBackdrop(dialog, beforeClose) {
    // The 'close' event runs on a later task. Stop sound at dismissal.
    if (beforeClose) dialog.addEventListener('cancel', beforeClose);
    dialog.addEventListener('click', event => {
      if (event.target === dialog || event.target.closest('.dismiss')) {
        beforeClose?.();
        dialog.close();
      }
    });
  }
  const film = $('#film');
  if (film?.showModal) {
    const video = $('video', film);
    const error = $('.media-error', film);
    closeFromBackdrop(film, () => video.pause());
    const watch = $('.watch');
    watch.setAttribute('aria-haspopup', 'dialog');
    watch.addEventListener('click', async event => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      pauseDemos();
      if (!film.open) film.showModal();
      error.hidden = true;
      video.poster = video.dataset.poster;
      video.src = watch.href;
      try { await video.play(); }
      catch (reason) {
        if (reason.name !== 'AbortError' && reason.name !== 'NotAllowedError') error.hidden = false;
      }
    });
    video.addEventListener('error', () => { if (video.hasAttribute('src')) error.hidden = false; });
    film.addEventListener('close', () => {
      if (film.open) return;
      video.pause();
      video.removeAttribute('src');
      video.removeAttribute('poster');
      video.load();
    });
  }

  const zoomLinks = $$('[data-zoom]');
  if (zoomLinks.length && typeof HTMLDialogElement !== 'undefined') {
    const zoom = document.createElement('dialog');
    zoom.className = 'zoom-dialog';
    zoom.innerHTML = '<button class="round dismiss" type="button" aria-label="关闭预览" autofocus>✕</button><img alt="">';
    document.body.append(zoom);
    const image = $('img', zoom);
    closeFromBackdrop(zoom);
    image.addEventListener('click', () => zoom.close());
    for (const link of zoomLinks) {
      link.addEventListener('click', event => {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        image.src = link.href;
        image.alt = $('img', link).alt;
        zoom.setAttribute('aria-label', image.alt);
        zoom.showModal();
      });
    }
  }


  const links = $$('.toc-links a').map(link => [link, document.getElementById(link.hash.slice(1))]);
  let queued = false;
  function syncContents() {
    queued = false;
    const shown = links.filter(([link, section]) => !link.hidden && !section.hidden);
    let active = shown[0]?.[0];
    const bar = $('.contents');
    const horizontal = matchMedia('(max-width: 800px)').matches;
    const top = nav.offsetHeight + (horizontal ? bar.offsetHeight : 0) + 68;
    for (const [link, section] of shown) {
      if (section.getBoundingClientRect().top < top) active = link;
    }
    if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2) {
      active = shown[shown.length - 1]?.[0];
    }
    for (const [link] of links) {
      if (link === active) {
        if (link.hasAttribute('aria-current')) continue;
        link.setAttribute('aria-current', 'location');
        const rail = horizontal ? link.parentElement : bar;
        const position = horizontal ? 'left' : 'top';
        const rect = rail.getBoundingClientRect();
        const item = link.getBoundingClientRect();
        const size = horizontal ? 'width' : 'height';
        if (item[position] < rect[position] || item[position] + item[size] > rect[position] + rect[size]) {
          rail.scrollBy({ [position]: item[position] - rect[position] + (item[size] - rect[size]) / 2, behavior: reduced.matches ? 'instant' : 'smooth' });
        }
      } else link.removeAttribute('aria-current');
    }
  }
  function trackPage() {
    if (queued || !links.length) return;
    queued = true;
    requestAnimationFrame(syncContents);
  }
  if (links.length) {
    window.addEventListener('scroll', trackPage, { passive: true });
    window.addEventListener('resize', trackPage);
    document.addEventListener('toggle', trackPage, true);
    trackPage();
  }

  const query = $('#query');
  if (query) {
    const normalize = text => text.normalize('NFKC').toLowerCase();
    const clear = $('.clear-query');
    const questions = $$('.faq-group details').map(answer => ({
      answer, text: normalize([answer.textContent, answer.dataset.terms, $('h2', answer.parentElement).textContent].join(' '))
    }));
    function filter() {
      const value = normalize(query.value.trim());
      const words = value.split(/\s+/).filter(Boolean);
      let count = 0;
      for (const { answer, text } of questions) {
        answer.hidden = !words.every(word => text.includes(word));
        if (!answer.hidden) count++;
      }
      for (const [link, section] of links) {
        section.hidden = !section.querySelector('details:not([hidden])');
        link.hidden = section.hidden;
      }
      $('.contents').classList.toggle('no-results', !count);
      clear.hidden = !value;
      $('.empty').hidden = count > 0;
      $('.results').textContent = (value ? '匹配到 ' : '共 ') + count + ' 个问题';
      trackPage();
    }
    $('.search-area').hidden = false;
    query.addEventListener('input', filter);
    clear.addEventListener('click', () => {
      query.value = '';
      filter();
      query.focus();
    });
    window.addEventListener('hashchange', () => {
      if (document.getElementById(location.hash.slice(1))?.closest('.faq-group') && query.value) {
        query.value = '';
        filter();
      }
    });
    filter();
  }
  for (const button of $$('.copy')) {
    button.hidden = false;
    button.addEventListener('click', async () => {
      const code = $('code', button.parentNode);
      const status = $('span', button);
      try {
        await navigator.clipboard.writeText(code.textContent);
        status.textContent = '已复制';
      } catch {
        const range = document.createRange();
        range.selectNodeContents(code);
        const selection = window.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        status.textContent = '已选中，请手动复制';
      }
      button.setAttribute('aria-label', status.textContent);
      setTimeout(() => {
        status.textContent = '复制';
        button.setAttribute('aria-label', '复制命令');
      }, 2400);
    });
  }
})();
