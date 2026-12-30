(function () {
    'use strict';
    const panel = document.getElementById('lvawg-panel');
    const form = panel.closest('form');
    const states = {up: 'Интерфейс поднят', off: 'Выключен', invalid: 'Ошибка профиля',
        conflict: 'Конфликт сетей или таблиц', routing: 'Проверьте подсеть и маршруты', failed: 'Ошибка запуска'};

    function network(value) {
        if (!value) return null;
        const parts = value.split('/');
        const octets = parts[0].split('.');
        if (parts.length !== 2 || !/^([1-9]|[12]\d|3[0-2])$/.test(parts[1]) || octets.length !== 4 ||
            !octets.every(v => /^(0|[1-9]\d{0,2})$/.test(v) && +v < 256) ||
            +octets[0] === 0 || +octets[0] === 127 || +octets[0] >= 224) {
            throw new Error('Укажите IPv4 с длиной префикса от /1 до /32.');
        }
        // Prototype's reduce() unwraps singletons instead of accumulating.
        let start = 0;
        for (const octet of octets) start = start * 256 + Number(octet);
        const size = 2 ** (32 - Number(parts[1]));
        if (start % size) throw new Error('Укажите адрес сети без битов хоста или используйте /32 для одного клиента.');
        return {start, end: start + size - 1};
    }

    function setup(slot) {
        const q = selector => slot.querySelector(selector);
        const data = slot.dataset;
        const saved = q('[name$="_saved"]'), enabled = q('[name$="_on"]');
        const conf = q('[name$="_conf"]'), src = q('[name$="_src"]');
        const toggle = q('.lv-enable'), file = q('[type=file]');
        const editor = q('.lv-editbox'), text = q('textarea');
        const note = q('.lv-note'), error = q('.lv-error');
        let busy = false;
        saved.value = data.saved === '1' ? '1' : '0';
        src.value = data.source;
        toggle.checked = data.enabled === '1';
        enabled.disabled = saved.disabled = src.disabled = false;
        const initial = () => saved.value === '1' ? 'Профиль сохранён. Для замены загрузите новый файл. Сохранённые ключи скрыты.' : '';
        note.textContent = initial();

        function render() {
            enabled.value = toggle.checked ? '1' : '0';
            const changed = !conf.disabled || enabled.value !== (data.enabled || '0') || src.value !== data.source;
            q('.lv-state').textContent = changed ? 'Не сохранено' : saved.value === '0' ? 'Нет профиля' :
                toggle.checked ? (states[data.status] || 'Ожидает применения') : 'Выключен';
            q('.lv-network').textContent = src.value || (saved.value === '1' ? 'Только туннель' : '');
            q('.lv-delete').hidden = saved.value !== '1';
            q('.lv-edit').textContent = conf.value ? 'Изменить импорт' : 'Вставить текст';
        }
        function fail(message) {
            slot.open = true;
            error.textContent = message;
        }
        function closeEditor() {
            text.value = '';
            editor.hidden = true;
            error.textContent = '';
        }
        function load(raw) {
            try {
                const result = window.lvCheckProfile(raw);
                conf.value = result.config;
                conf.disabled = false;
                saved.value = '1';
                closeEditor();
                note.textContent = 'Профиль проверен. Пиров: ' + result.peers + '. Для запуска включите туннель и примените настройки.' +
                    (result.dns ? ' DNS из файла не применяется.' : '');
                render();
                return true;
            } catch (err) { fail(err.message); return false; }
        }
        toggle.onchange = src.oninput = () => { error.textContent = ''; render(); };
        q('.lv-edit').onclick = () => {
            if (editor.hidden) text.value = conf.value;
            editor.hidden = false;
            text.focus();
        };
        q('.lv-check').onclick = () => load(text.value);
        q('.lv-cancel').onclick = closeEditor;
        q('.lv-delete').onclick = () => {
            if (!window.confirm('Удалить профиль ' + data.slot + ' и его ключи при сохранении?')) return;
            closeEditor();
            conf.disabled = false;
            conf.value = src.value = '';
            saved.value = '0';
            toggle.checked = false;
            note.textContent = 'Профиль будет удалён при сохранении.';
            render();
        };
        file.onchange = () => {
            const selected = file.files[0];
            if (!selected) return;
            file.value = '';
            if (selected.size > 65536) return fail('Выберите текстовый файл не более 64 КиБ.');
            const reader = new FileReader();
            busy = true;
            reader.onload = () => load(reader.result);
            reader.onerror = () => fail('Не удалось прочитать файл.');
            reader.onloadend = () => { busy = false; };
            reader.readAsText(selected);
        };
        render();
        return function prepare(ranges) {
            error.textContent = '';
            if (busy) return fail('Дождитесь окончания чтения файла.');
            if (!editor.hidden && !load(text.value)) return false;
            src.value = src.value.trim();
            render();
            if (toggle.checked && saved.value !== '1') return fail('Сначала загрузите профиль или выключите туннель.');
            try {
                const net = network(src.value);
                if (net && toggle.checked) {
                    const conflict = ranges.find(r => r.start <= net.end && r.end >= net.start);
                    if (conflict) return fail('Подсеть пересекается с профилем ' + conflict.slot + '.');
                    ranges.push({start: net.start, end: net.end, slot: data.slot});
                }
            } catch (err) { return fail(err.message); }
            return true;
        };
    }
    // DD-WRT's Prototype replaces Array.from with a version that ignores the mapper.
    const slots = [];
    for (const slot of panel.querySelectorAll('.lv-slot')) slots.push(setup(slot));
    if (!panel.querySelector('[data-saved="1"]')) panel.querySelector('.lv-slot').open = true;
    // DD-WRT's footer calls form.submit() directly, without dispatching a submit event.
    for (const action of ['to_apply', 'to_submit']) {
        const original = window[action];
        window[action] = function (target) {
            const ranges = [];
            if (target === form && !slots.every(prepare => prepare(ranges))) {
                panel.querySelector('.lv-error:not(:empty)').scrollIntoView({block: 'center'});
                return false;
            }
            return original.apply(this, arguments);
        };
    }
})();