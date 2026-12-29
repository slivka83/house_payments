const money = new Intl.NumberFormat('ru-RU', {minimumFractionDigits: 2, maximumFractionDigits: 2});
const compact = new Intl.NumberFormat('ru-RU', {maximumFractionDigits: 0});
const PALETTE = ['#2f6fed', '#e0518a', '#f2a93b', '#2eb872', '#8a63d2', '#3aa8c1', '#d9534f', '#7cb342', '#b07aa1', '#667085', '#f06292', '#26a69a'];
const VALUE_LABELS = {charged: 'Начислено, ₽', volume: 'Объём'};
const DEPENDENCY_HINTS = {
  variable: 'Размер зависит от вас: объём считается по показаниям счётчика или нормативу (в том числе если показания не переданы).',
  shared: 'Общедомовой ресурс (ОДН/КР на СОИ): расход на подъезды, лифты и другие общие зоны. Считается по общедомовому счётчику и распределяется между собственниками; ваши личные показания на размер не влияют.',
  fixed: 'Размер статичный: плата за площадь/месяц или по решению общего собрания, от объёма личного потребления не зависит.',
  unknown: 'Размер не классифицирован: в платёжке нет расшифровки по услугам.',
};
const MONTHS_RU = ['янв', 'фев', 'мар', 'апр', 'май', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'];
const stackTotalsPlugin = {
  id: 'stackTotals',
  afterDatasetsDraw(chart) {
    if (chart.config.type !== 'bar') return;
    const {ctx} = chart;
    const color = getComputedStyle(document.documentElement).getPropertyValue('--text') || '#000';
    ctx.save();
    ctx.font = '600 12px -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif';
    ctx.fillStyle = color;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'bottom';
    for (let index = 0; index < chart.data.labels.length; index += 1) {
      let total = 0;
      let top = Infinity;
      let x = null;
      chart.data.datasets.forEach((dataset, datasetIndex) => {
        const meta = chart.getDatasetMeta(datasetIndex);
        const element = meta.data[index];
        if (!element || meta.hidden) return;
        total += Number(dataset.data[index]) || 0;
        if (element.y < top) top = element.y;
        x = element.x;
      });
      if (!isFinite(top) || x === null || total === 0) continue;
      ctx.fillText(compact.format(total), x, top - 4);
    }
    ctx.restore();
  },
};
let categoriesChart = null;
let payload = null;
let chartColors = {};
let selectedService = null;
let loadRequestId = 0;
const hiddenServices = new Set();
const ORDER_STORAGE_KEY = 'housePayments.serviceOrder.v1';
let displayOrder = [];
let orderCustomized = false;
let draggingService = null;
let suppressLegendClick = false;
const dataCache = new Map();
const quantityFmt = new Intl.NumberFormat('ru-RU', {maximumFractionDigits: 4});

function monthTitle(items) {
  if (!items.length) return '';
  const month = (payload.categories.months || [])[items[0].dataIndex];
  return month ? formatMonth(month) : '';
}

function receiptUrl(month, supplier) {
  let url = '/api/receipt_pdf?month=' + encodeURIComponent(month);
  if (supplier) url += '&supplier=' + encodeURIComponent(supplier);
  return url;
}

function serviceSupplierKey(service) {
  const map = (payload && payload.categories && payload.categories.supplierKeys) || {};
  const keys = map[service] || [];
  return keys.length === 1 ? keys[0] : null;
}

function monthLink(month, service) {
  const supplier = service ? serviceSupplierKey(service) : null;
  return '<a class="month-link" href="' + receiptUrl(month, supplier) + '" target="_blank" rel="noopener" title="Открыть квитанцию">'
    + formatMonth(month) + '</a>';
}

function openReceipt(month, supplier) {
  if (!month) return;
  window.open(receiptUrl(month, supplier), '_blank', 'noopener');
}

function chartService(chart, element) {
  const value = (payload.categories && payload.categories.value) || 'charged';
  if (value === 'volume') return selectedService;
  if (chart.config.type === 'doughnut') return chart.data.labels[element.index] || null;
  const dataset = chart.data.datasets[element.datasetIndex];
  return (dataset && dataset.label) || null;
}

function monthFromChart(event, chart) {
  const months = (payload.categories && payload.categories.months) || [];
  if (!chart.scales || !chart.scales.x || event.x === undefined || event.x === null) return null;
  const value = chart.scales.x.getValueForPixel(event.x);
  if (value === undefined || value === null || Number.isNaN(value)) return null;
  const index = Math.max(0, Math.min(months.length - 1, Math.round(value)));
  return months[index] || null;
}

const chartReceiptOptions = {
  onHover: (event, elements, chart) => {
    const target = event.native && event.native.target;
    if (target) target.style.cursor = elements.length ? 'pointer' : 'default';
  },
  onClick: (event, elements, chart) => {
    const months = (payload.categories && payload.categories.months) || [];
    let month = null;
    let supplier = null;
    if (elements && elements.length) {
      month = months[elements[0].index] || null;
      const service = chartService(chart, elements[0]);
      if (service) supplier = serviceSupplierKey(service);
    }
    if (!month) month = monthFromChart(event, chart);
    openReceipt(month, supplier);
  },
};

function escapeHtml(text) {
  return String(text).replace(/[&<>"']/g, (char) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[char]));
}

const SERVICE_HINTS = {
  'СОДЕРЖАНИЕ ЖИЛОГО ПОМЕЩЕНИЯ': 'Плата управляющей компании за содержание общего имущества дома: уборка подъездов и придомовой территории, текущий ремонт, обслуживание лифтов, инженерных сетей и кровли, управление домом. Минимальный перечень работ — по постановлению Правительства РФ № 290; размер платы утверждает общее собрание собственников. Тариф — за 1 кв.м площади.',
  'ВЗНОС НА КАПИТАЛЬНЫЙ РЕМОНТ': 'Обязательный взнос собственника в фонд капитального ремонта (ЖК РФ, ст. 154). За счёт фонда ремонтируют крышу, фасад, лифты и инженерные сети. Минимальный размер взноса устанавливает регион; деньги собирает региональный оператор или спецсчёт дома. Платят собственники, а не наниматели.',
  'ЭЛЕКТРОСНАБЖЕНИЕ ДЕНЬ ОДН': 'Электроэнергия на содержание общего имущества по дневной зоне тарифа: освещение подъездов и двора, лифты, насосы, вентиляция. Считается по нормативу с перерасчётом по общедомовому счётчику (ОДПУ) и делится между квартирами пропорционально площади.',
  'ЭЛЕКТРОСНАБЖЕНИЕ НОЧЬ ОДН': 'Электроэнергия на содержание общего имущества по ночной (дешёвой) зоне тарифа. Считается по нормативу или общедомовому счётчику и распределяется между квартирами пропорционально площади.',
  'ЭЛЕКТРОЭНЕРГИЯ (Т1) ДЕНЬ': 'Электроэнергия в квартире по дневному тарифу (в Московской области обычно 7:00–23:00). Расход — разница показаний счётчика, объём умножается на дневной тариф; в счёте Мосэнергосбыта видны показания: старт → конец.',
  'ЭЛЕКТРОЭНЕРГИЯ (Т2) НОЧЬ': 'Электроэнергия в квартире по ночному тарифу (обычно 23:00–7:00) — он ниже дневного. Нужен двухтарифный счётчик; расход умножается на ночной тариф.',
  'ЖКУ (ИТОГ ПО КВИТАНЦИИ)': 'Итоговая сумма из квитанции, в которой нет расшифровки по услугам (только общая сумма к оплате). Показывается, если за этот месяц нет детальной квитанции от другого поставщика.',
  'ПОДОГРЕВ ВОДЫ ДЛЯ ГВС': 'Компонент «тепловая энергия» двухкомпонентного тарифа ГВС: сколько тепла (Гкал) потрачено на нагрев холодной воды до горячей. Оплачивается ресурсоснабжающей организации отдельно от самой воды — компонента «теплоноситель».',
  'ВОДООТВЕДЕНИЕ ОДН': 'Отведение сточных вод на содержание общего имущества (КР на СОИ): смывы при уборке подъездов, санузлы МОП. Входит в плату за содержание жилого помещения и распределяется между квартирами пропорционально площади.',
  'ХОЛОДНОЕ В/С ОДН': 'Холодная вода на содержание общего имущества (КР на СОИ, раньше — ОДН): уборка подъездов, санузлы МОП, полив газонов, промывка систем. Считается по нормативу с перерасчётом по общедомовому счётчику и делится между квартирами по площади.',
  'ОБРАЩЕНИЕ С ТКО': 'Вывоз, сортировка и переработка твёрдых коммунальных отходов. Коммунальная услуга с 2019 года; оказывает региональный оператор. В Московской области тариф считается по площади квартиры, в других регионах — по числу жильцов.',
  'ВОДООТВЕДЕНИЕ': 'Плата за отведение и очистку сточных вод: всё, что уходит из квартиры в канализацию. Объём обычно равен сумме холодной и горячей воды по счётчикам или нормативам. Это коммунальная услуга.',
  'ХОЛОДНОЕ В/С': 'Плата за холодную воду в квартиру: питьё, готовка, санузел. Считается по индивидуальному счётчику (ИПУ), а если его нет — по нормативу на человека. Вода на общедомовые нужды оплачивается отдельной строкой (КР на СОИ).',
  'ГОРЯЧЕЕ В/С (НОСИТЕЛЬ)': 'При двухкомпонентном тарифе ГВС эта строка — компонент «теплоноситель»: сама горячая вода (куб. м). Нагрев воды оплачивается отдельно как тепловая энергия (Гкал) — строка «Подогрев воды для ГВС». При одноставочном тарифе вся горячая вода идёт одной строкой.',
  'Отопление': 'Тепловая энергия (Гкал) на отопление квартиры. Платят равными долями 1/12 круглый год или только в отопительный сезон — зависит от региона и решения. В доме с общедомовым счётчиком объём распределяется между квартирами по площади.',
  'ТЕПЛОСНАБЖЕНИЕ': 'Тепловая энергия на отопление квартиры: от котельной или ТЭЦ. В большинстве домов Московской области платят равными долями круглый год (1/12); при расчёте по факту — только в отопительный сезон.',
  'ГАЗОСНАБЖЕНИЕ': 'Газ для плиты, водонагревателя или котла. Оплата — по счётчику, при его отсутствии — по нормативу на человека; тариф и норматив зависят от назначения газа (плита/котёл) и региона.',
  'ОХРАНА': 'Услуга охраны дома: пост, видеонаблюдение, пульт, обход территории. Дополнительная жилищная услуга; её вводят решением общего собрания собственников, размер платы утверждает собрание.',
  'ДОБРОВОЛЬНОЕ СТРАХОВАНИЕ': 'Добровольная страховка жилья от затопления, пожара и других аварий. Не обязательна: можно исключить из квитанции заявлением. В ЕПД её показывают отдельно — суммы «с учётом» и «без учёта добровольного страхования».',
  'УСЛУГИ КОНСЬЕРЖА': 'Работа консьержа: пропускной режим, порядок в подъезде, приём заявок жильцов. Дополнительная жилищная услуга, её вводят решением общего собрания; оплата — за месяц или с 1 кв.м площади.',
  'ДОМОФОН': 'Обслуживание домофона и подъездных замков: ремонт, замена трубок, связь, абонентское обслуживание. Относится к дополнительным жилищным услугам.',
};

const GROUP_HINTS = {
  'Жилищные услуги': 'Плата за жилое помещение (ЖК РФ, ст. 154): управление домом, содержание и текущий ремонт общего имущества, взнос на капремонт, а также дополнительные услуги по решению общего собрания (охрана, консьерж, домофон). Деньги получают управляющая компания, ТСЖ или подрядчики.',
  'Общедомовые нужды (КР на СОИ)': 'Коммунальные ресурсы (КР) на содержание общего имущества: вода, водоотведение и электроэнергия для подъездов, лифтов, освещения двора, полива. С 2017 года входят в плату за содержание жилого помещения, а не в коммунальные услуги квартиры. Считаются по нормативу с перерасчётом по общедомовому счётчику (ОДПУ).',
  'Коммунальные услуги': 'Ресурсы, которые потребляет квартира: холодная и горячая вода, водоотведение, электроэнергия, отопление, газ, обращение с ТКО. Считаются по счётчикам или нормативам; деньги идут ресурсоснабжающим организациям. Обращение с ТКО — коммунальная услуга с 2019 года.',
  'Иные услуги': 'Дополнительные и добровольные услуги, не входящие в содержание дома и коммунальные ресурсы: добровольное страхование, антенна, радиоточка. От страхования можно отказаться заявлением.',
  'Прочие услуги': 'Строки из платёжных документов, которые не удалось отнести к жилищным, коммунальным или иным услугам.',
  'Услуги': 'Услуги из вашего платёжного документа.',
};

function supplierNames(service) {
  const map = (payload && payload.categories && payload.categories.suppliers) || {};
  return map[service] || [];
}

function supplierNote(service) {
  const list = (payload && payload.categories && payload.categories.suppliersList) || [];
  if (list.length < 2) return '';
  const names = supplierNames(service);
  return names.length ? ' · ' + names.join(', ') : '';
}

function readingValue(value) {
  return value === null || value === undefined ? '—' : quantityFmt.format(value);
}

function readingNote(service, index) {
  const categories = (payload && payload.categories) || {};
  const month = (categories.months || [])[index];
  const reading = ((categories.readings || {})[service] || {})[month];
  if (!reading || (reading.start === null && reading.end === null)) return '';
  return ' (показания: ' + readingValue(reading.start) + ' → ' + readingValue(reading.end) + ')';
}

function serviceKind(service) {
  return ((payload && payload.categories && payload.categories.kinds) || {})[service] || null;
}

function serviceTip(service) {
  const names = supplierNames(service);
  const parts = [serviceHint(service)];
  const dependency = DEPENDENCY_HINTS[serviceKind(service)];
  if (dependency) parts.push(dependency);
  if (names.length) parts.push('Поставщик: ' + names.join(', '));
  return parts.join('\n\n');
}

function serviceHint(service) {
  if (SERVICE_HINTS[service]) return SERVICE_HINTS[service];
  const upper = String(service).toUpperCase();
  const shared = /(^|[^А-ЯЁ])(ОДН|СОИ|КРСОИ|КР)([^А-ЯЁ]|$)/.test(upper) || upper.includes('ОБЩЕДОМ');
  if (shared) {
    if (upper.includes('ХОЛОДН')) return SERVICE_HINTS['ХОЛОДНОЕ В/С ОДН'];
    if (upper.includes('ГОРЯЧ')) return 'Горячая вода на содержание общего имущества: уборка подъездов, санузлы МОП. Считается по нормативу или общедомовому счётчику и делится между квартирами по площади.';
    if (upper.includes('ВОДООТВЕД')) return SERVICE_HINTS['ВОДООТВЕДЕНИЕ ОДН'];
    if (upper.includes('ЭЛЕКТРО')) return SERVICE_HINTS['ЭЛЕКТРОСНАБЖЕНИЕ ДЕНЬ ОДН'];
    return 'Коммунальный ресурс на содержание общего имущества (КР на СОИ): расход на подъезды, лифты и другие общие зоны. Входит в плату за содержание жилого помещения.';
  }
  if (upper.startsWith('ХОЛОДН')) return SERVICE_HINTS['ХОЛОДНОЕ В/С'];
  if (upper.startsWith('ГОРЯЧ')) return SERVICE_HINTS['ГОРЯЧЕЕ В/С (НОСИТЕЛЬ)'];
  if (upper.startsWith('ВОДООТВЕД')) return SERVICE_HINTS['ВОДООТВЕДЕНИЕ'];
  if (upper.startsWith('ПОДОГРЕВ')) return SERVICE_HINTS['ПОДОГРЕВ ВОДЫ ДЛЯ ГВС'];
  if (upper.startsWith('ЭЛЕКТРО')) return 'Платим за электроэнергию в квартире: свет, бытовая техника, готовка. Расход — по счётчику, тариф зависит от зоны суток.';
  if (upper.includes('КАПИТАЛЬН') || upper.includes('КАПРЕМОНТ')) return SERVICE_HINTS['ВЗНОС НА КАПИТАЛЬНЫЙ РЕМОНТ'];
  if (upper.includes('СОДЕРЖАНИЕ')) return SERVICE_HINTS['СОДЕРЖАНИЕ ЖИЛОГО ПОМЕЩЕНИЯ'];
  if (upper.includes('ТЕПЛ') || upper.includes('ОТОПЛ')) return SERVICE_HINTS['Отопление'];
  if (upper.includes('ГАЗ')) return SERVICE_HINTS['ГАЗОСНАБЖЕНИЕ'];
  if (upper.includes('ТКО') || upper.includes('ОТХОД')) return SERVICE_HINTS['ОБРАЩЕНИЕ С ТКО'];
  if (upper.includes('СТРАХОВАН')) return SERVICE_HINTS['ДОБРОВОЛЬНОЕ СТРАХОВАНИЕ'];
  if (upper.includes('КОНСЬЕРЖ')) return SERVICE_HINTS['УСЛУГИ КОНСЬЕРЖА'];
  if (upper.includes('ОХРАН')) return SERVICE_HINTS['ОХРАНА'];
  if (upper.includes('ДОМОФОН')) return SERVICE_HINTS['ДОМОФОН'];
  return 'Строка из вашей квитанции. Точную расшифровку смотрите в квитанции — кликните по месяцу на графике или в таблице.';
}

function groupHint(group) {
  return GROUP_HINTS[group] || GROUP_HINTS['Услуги'];
}

function tipHtml(text) {
  const escaped = escapeHtml(text);
  return '<span class="legend-tip" tabindex="0" role="note" aria-label="' + escaped
    + '" data-tip="' + escaped + '">?</span>';
}

function withAlpha(hex, alpha) {
  const match = /^#?([0-9a-f]{6})$/i.exec(hex || '');
  if (!match) return hex;
  const value = parseInt(match[1], 16);
  const r = (value >> 16) & 255;
  const g = (value >> 8) & 255;
  const b = value & 255;
  return 'rgba(' + r + ', ' + g + ', ' + b + ', ' + alpha + ')';
}

const DIMMED_COLOR = 'rgba(158, 164, 178, 0.18)';

function themeTextColor() {
  const color = getComputedStyle(document.documentElement).getPropertyValue('--text');
  return (color || '#1c2333').trim();
}

function applyHighlight(service) {
  if (!categoriesChart || typeof Chart === 'undefined') return;
  const type = categoriesChart.config.type;
  const outline = themeTextColor();
  const active = [];
  if (type === 'bar') {
    categoriesChart.data.datasets.forEach((dataset, datasetIndex) => {
      const base = chartColors[dataset.label] || dataset.backgroundColor;
      const isTarget = service === null || dataset.label === service;
      dataset.backgroundColor = isTarget ? base : DIMMED_COLOR;
      if (service !== null && isTarget) {
        dataset.borderColor = withAlpha(outline, 0.75);
        dataset.borderWidth = 2;
        categoriesChart.data.labels.forEach((_, index) => active.push({datasetIndex, index}));
      } else {
        dataset.borderColor = 'rgba(0, 0, 0, 0)';
        dataset.borderWidth = 0;
      }
    });
  } else if (type === 'doughnut') {
    const dataset = categoriesChart.data.datasets[0];
    dataset.backgroundColor = categoriesChart.data.labels.map((label) => {
      const base = chartColors[label] || '#cccccc';
      return (service === null || label === service) ? base : DIMMED_COLOR;
    });
    dataset.borderColor = categoriesChart.data.labels.map((label) =>
      service !== null && label === service ? withAlpha(outline, 0.75) : 'rgba(0, 0, 0, 0)');
    dataset.borderWidth = 2;
    if (service !== null) {
      categoriesChart.data.labels.forEach((label, index) => {
        if (label === service) active.push({datasetIndex: 0, index});
      });
    }
  }
  if (typeof categoriesChart.setActiveElements === 'function') {
    categoriesChart.setActiveElements(active);
  }
  categoriesChart.update();
}

const valueSelect = document.getElementById('value');
const monthsSelect = document.getElementById('months');
const dependencySelect = document.getElementById('dependency');
let filteredServiceNames = [];

function parseMonth(month) {
  const match = /^(\d{4})-(0[1-9]|1[0-2])$/.exec(String(month || ''));
  if (!match) return null;
  return {year: Number(match[1]), monthIndex: Number(match[2]) - 1};
}

function formatMonth(month) {
  const parsed = parseMonth(month);
  return parsed ? MONTHS_RU[parsed.monthIndex] + ' ' + parsed.year : String(month || '');
}

function formatMonthAxis(month) {
  const parsed = parseMonth(month);
  return parsed ? [MONTHS_RU[parsed.monthIndex], String(parsed.year).slice(-2)] : ['', ''];
}

function renderValue(amount) {
  return amount ? money.format(amount) : '—';
}

function createChart(config) {
  if (categoriesChart) categoriesChart.destroy();
  const canvas = document.getElementById('categoriesChart');
  return canvas ? new Chart(canvas, config) : null;
}

function buildVolumeChart(categories, months, units) {
  const chargedMap = (categories.charged || {})[selectedService] || {};
  const volumeMap = (categories.volumes || {})[selectedService] || {};
  const unit = units[selectedService] || '';
  return createChart({
    type: 'bar',
    data: {
      labels: months.map(formatMonthAxis),
      datasets: [
        {
          label: 'Начислено, ₽',
          data: months.map((month) => chargedMap[month] || 0),
          backgroundColor: '#2f6fed',
          borderRadius: 3,
          yAxisID: 'y',
        },
        {
          label: 'Объём' + (unit ? ', ' + unit : ''),
          data: months.map((month) => volumeMap[month] || 0),
          backgroundColor: '#2eb872',
          borderRadius: 3,
          yAxisID: 'y1',
        },
      ],
    },
    options: {
      ...chartReceiptOptions,
      responsive: true,
      maintainAspectRatio: false,
      interaction: {mode: 'nearest', intersect: true},
      scales: {
        x: {grid: {display: false}},
        y: {
          position: 'left',
          ticks: {callback: (value) => compact.format(value)},
          title: {display: true, text: 'Начислено, ₽'},
        },
        y1: {
          position: 'right',
          grid: {drawOnChartArea: false},
          ticks: {callback: (value) => quantityFmt.format(value)},
          title: {display: true, text: unit || 'Объём'},
        },
      },
      plugins: {
        legend: {display: false},
        tooltip: {
          callbacks: {
            title: monthTitle,
            label: (context) => {
              if (context.dataset.yAxisID === 'y1') {
                return context.dataset.label + ': ' + quantityFmt.format(context.parsed.y)
                  + readingNote(selectedService, context.dataIndex) + supplierNote(selectedService);
              }
              return context.dataset.label + ': ' + money.format(context.parsed.y) + ' ₽' + supplierNote(selectedService);
            },
          },
        },
      },
    },
  });
}

function buildDoughnutChart(categories, months, visibleEntries, colors) {
  const entries = visibleEntries.slice();
  return createChart({
    type: 'doughnut',
    data: {
      labels: entries.map(([service]) => service),
      datasets: [{
        data: entries.map(([, byMonth]) => byMonth[months[0]] || 0),
        backgroundColor: entries.map(([service]) => colors[service]),
      }],
    },
    options: {
      ...chartReceiptOptions,
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {display: false},
        tooltip: {callbacks: {label: (context) => context.label + ': ' + money.format(context.parsed) + ' ₽' + supplierNote(context.label)}},
      },
    },
  });
}

function buildStackedChart(categories, months, visibleEntries, colors) {
  return createChart({
    type: 'bar',
    data: {
      labels: months.map(formatMonthAxis),
      datasets: visibleEntries.slice().reverse().map(([service, byMonth]) => ({
        label: service,
        data: months.map((month) => byMonth[month] || 0),
        backgroundColor: colors[service],
        stack: 'charges',
        borderRadius: 3,
      })),
    },
    plugins: [stackTotalsPlugin],
    options: {
      ...chartReceiptOptions,
      responsive: true,
      maintainAspectRatio: false,
      interaction: {mode: 'nearest', intersect: true},
      layout: {padding: {top: 20}},
      scales: {
        x: {stacked: true, grid: {display: false}},
        y: {stacked: true, ticks: {callback: (value) => compact.format(value)}, title: {display: true, text: VALUE_LABELS[categories.value] || categories.value}},
      },
      plugins: {
        legend: {display: false},
        tooltip: {
          callbacks: {
            title: monthTitle,
            label: (context) => context.dataset.label + ': ' + money.format(context.parsed.y) + ' ₽' + supplierNote(context.dataset.label),
          },
        },
      },
    },
  });
}

function buildVolumeTable(categories, months, units) {
  const chargedMap = (categories.charged || {})[selectedService] || {};
  const volumeMap = (categories.volumes || {})[selectedService] || {};
  const readingsMap = (categories.readings || {})[selectedService] || {};
  const hasReadings = Object.keys(readingsMap).length > 0;
  const unit = units[selectedService] || '';
  let chargedSum = 0;
  let volumeSum = 0;
  let html = '<thead><tr><th>Месяц</th><th>Начислено, ₽</th><th>Объём' + (unit ? ' (' + escapeHtml(unit) + ')' : '') + '</th>'
    + (hasReadings ? '<th>Показания</th>' : '') + '</tr></thead><tbody>';
  for (const month of months) {
    const charged = chargedMap[month] || 0;
    const volume = volumeMap[month] || 0;
    const reading = readingsMap[month];
    chargedSum += charged;
    volumeSum += volume;
    html += '<tr><td>' + monthLink(month, selectedService) + '</td><td>' + renderValue(charged) + '</td><td>' + (volume ? quantityFmt.format(volume) : '—') + '</td>'
      + (hasReadings ? '<td>' + (reading ? readingValue(reading.start) + ' → ' + readingValue(reading.end) : '—') + '</td>' : '')
      + '</tr>';
  }
  html += '</tbody><tfoot><tr><td>ИТОГО</td><td>' + renderValue(chargedSum) + '</td><td>' + (volumeSum ? quantityFmt.format(volumeSum) : '—') + '</td>'
    + (hasReadings ? '<td></td>' : '') + '</tr></tfoot>';
  return html;
}

function buildChargesTable(categories, months, filteredServiceNames) {
  const services = categories.services || {};
  const tableTotals = {};
  for (const month of months) {
    tableTotals[month] = filteredServiceNames.reduce(
      (sum, service) => sum + ((services[service] || {})[month] || 0),
      0
    );
  }
  const tableGrandTotal = months.reduce((sum, month) => sum + tableTotals[month], 0);
  let html = '<thead><tr><th>Услуга</th>';
  for (const month of months) html += '<th>' + monthLink(month) + '</th>';
  html += '<th>Итого</th></tr></thead><tbody>';
  for (const service of filteredServiceNames) {
    const byMonth = services[service] || {};
    const sum = Object.values(byMonth).reduce((acc, value) => acc + value, 0);
    const names = supplierNames(service);
    const showSupplier = names.length > 1;
    html += '<tr><td>' + escapeHtml(service)
      + (showSupplier ? '<span class="service-supplier">' + escapeHtml(names.join(', ')) + '</span>' : '')
      + '</td>';
    for (const month of months) html += '<td>' + renderValue(byMonth[month]) + '</td>';
    html += '<td><b>' + renderValue(sum) + '</b></td></tr>';
  }
  html += '</tbody>';
  html += '<tfoot><tr><td>ИТОГО</td>';
  for (const month of months) html += '<td>' + renderValue(tableTotals[month]) + '</td>';
  html += '<td>' + renderValue(tableGrandTotal) + '</td></tr></tfoot>';
  return html;
}

function defaultServiceOrder(categories) {
  const services = categories.services || {};
  const groups = categories.groups && Object.keys(categories.groups).length
    ? categories.groups
    : {'Услуги': Object.keys(services)};
  const order = [];
  const seen = new Set();
  for (const names of Object.values(groups).reverse()) {
    for (let index = names.length - 1; index >= 0; index -= 1) {
      const service = names[index];
      if (service in services && !seen.has(service)) {
        order.push(service);
        seen.add(service);
      }
    }
  }
  for (const service of Object.keys(services)) {
    if (!seen.has(service)) {
      order.push(service);
      seen.add(service);
    }
  }
  return order;
}

function readStoredOrder() {
  try {
    const raw = window.localStorage.getItem(ORDER_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter((item) => typeof item === 'string') : [];
  } catch (error) {
    return [];
  }
}

function writeStoredOrder(order) {
  try {
    window.localStorage.setItem(ORDER_STORAGE_KEY, JSON.stringify(order));
  } catch (error) {
    // Приватный режим или отключённое хранилище: порядок останется до перезагрузки.
  }
}

function clearStoredOrder() {
  try {
    window.localStorage.removeItem(ORDER_STORAGE_KEY);
  } catch (error) {
    // Хранилище недоступно — сбрасывать нечего.
  }
}

function mergeServiceOrder(defaultOrder, storedOrder) {
  const result = [];
  const seen = new Set();
  for (const service of storedOrder) {
    if (typeof service !== 'string' || seen.has(service)) continue;
    result.push(service);
    seen.add(service);
  }
  for (const service of defaultOrder) {
    if (seen.has(service)) continue;
    let insertAt = result.length;
    const defaultIndex = defaultOrder.indexOf(service);
    for (let index = defaultIndex + 1; index < defaultOrder.length; index += 1) {
      const position = result.indexOf(defaultOrder[index]);
      if (position !== -1) {
        insertAt = position;
        break;
      }
    }
    result.splice(insertAt, 0, service);
    seen.add(service);
  }
  return result;
}

function reorderService(order, source, target, after) {
  if (source === target) return order;
  const next = order.filter((service) => service !== source);
  let index = next.indexOf(target);
  if (index === -1) return order;
  if (after) index += 1;
  next.splice(index, 0, source);
  return next;
}

function clearDropMarkers() {
  document.querySelectorAll('.legend-item.drop-before, .legend-item.drop-after').forEach((item) => {
    item.classList.remove('drop-before', 'drop-after');
  });
}

function updateOrderControls() {
  const reset = document.getElementById('resetOrder');
  if (reset) reset.hidden = !orderCustomized && readStoredOrder().length === 0;
}

function setNotice(text, isError) {
  const notice = document.getElementById('categoriesNotice');
  if (!notice) return;
  notice.classList.toggle('error', Boolean(isError));
  if (text) {
    notice.hidden = false;
    notice.textContent = text;
  } else {
    notice.hidden = true;
    notice.textContent = '';
  }
}

function showError(message) {
  console.error(message);
  setNotice('Ошибка: ' + message, true);
}

function applyPayload(data) {
  payload = data;
  renderCategories();
}

async function loadData(force) {
  const key = monthsSelect.value + '|' + valueSelect.value;
  if (force) {
    // после пересканирования все сохранённые ответы могут быть устаревшими
    dataCache.clear();
  }
  // Номер запроса увеличиваем и при попадании в кэш: иначе медленный
  // предыдущий ответ может перезаписать уже показанные данные.
  const requestId = ++loadRequestId;
  if (!force && dataCache.has(key)) {
    applyPayload(dataCache.get(key));
    return;
  }

  const params = new URLSearchParams({
    months: monthsSelect.value,
    value: valueSelect.value,
  });
  if (force) params.set('force', '1');
  try {
    const response = await fetch('/api/data?' + params.toString());
    let data;
    try {
      data = await response.json();
    } catch (parseError) {
      throw new Error('Некорректный ответ сервера (HTTP ' + response.status + ')');
    }
    if (!response.ok) throw new Error((data && data.message) || ('HTTP ' + response.status));
    if (requestId !== loadRequestId) return;
    if (force) dataCache.clear();
    dataCache.set(key, data);
    if (dataCache.size > 24) {
      dataCache.delete(dataCache.keys().next().value);
    }
    applyPayload(data);
  } catch (error) {
    if (requestId === loadRequestId) showError(error.message || String(error));
  }
}

function renderCategories() {
  const categories = payload.categories;
  const months = categories.months || [];

  if (!months.length) {
    setNotice(
      categories.error
        || 'В БД нет разобранных платёжек за выбранный период. Положите PDF в data/receipts/<поставщик>/ и нажмите кнопку обновления (⟳).',
      Boolean(categories.error)
    );
    if (categoriesChart) categoriesChart.destroy();
    categoriesChart = null;
    filteredServiceNames = [];
    chartColors = {};
    displayOrder = [];
    const filterNotice = document.getElementById('filterNotice');
    if (filterNotice) filterNotice.hidden = true;
    const legend = document.getElementById('legend');
    if (legend) legend.innerHTML = '';
    document.getElementById('categoriesTable').innerHTML = '';
    updateOrderControls();
    return;
  }

  if (categories.error) {
    setNotice(categories.error, true);
  } else if (categories.warning) {
    setNotice(categories.warning, false);
  } else {
    setNotice('', false);
  }

  const services = categories.services || {};
  const units = categories.units || {};
  const kinds = categories.kinds || {};
  const dependency = dependencySelect ? dependencySelect.value : 'all';
  const isVolume = categories.value === 'volume';
  const legendToolbar = document.getElementById('legendToolbar');
  if (legendToolbar) legendToolbar.style.display = isVolume ? 'none' : '';

  const orderedServices = (categories.order && categories.order.length ? categories.order : Object.keys(services))
    .filter((service) => service in services);
  const colorEntries = orderedServices.map((service) => [service, services[service]]);
  const colors = {};
  colorEntries.forEach(([service], index) => {
    colors[service] = PALETTE[index % PALETTE.length];
  });
  chartColors = colors;

  const defaultOrder = defaultServiceOrder(categories);
  displayOrder = mergeServiceOrder(
    defaultOrder,
    displayOrder.length ? displayOrder : readStoredOrder()
  );
  updateOrderControls();
  const visualServices = displayOrder.filter((service) => service in services);
  const visualSet = new Set(visualServices);
  for (const service of Object.keys(services)) {
    if (!visualSet.has(service)) {
      visualServices.push(service);
      visualSet.add(service);
    }
  }

  filteredServiceNames = visualServices.filter((service) =>
    dependency === 'all' || kinds[service] === dependency
  );
  const filterNotice = document.getElementById('filterNotice');
  if (filterNotice) {
    filterNotice.hidden = filteredServiceNames.length > 0;
    filterNotice.textContent = filteredServiceNames.length
      ? ''
      : 'В выбранном фильтре нет услуг за этот период.';
  }
  if (!filteredServiceNames.length) {
    if (categoriesChart) categoriesChart.destroy();
    categoriesChart = null;
    document.getElementById('categoriesTable').innerHTML = '';
    renderLegend({}, colors, isVolume);
    fitChart();
    return;
  }

  const filteredSet = new Set(filteredServiceNames);
  const filteredEntries = filteredServiceNames.map((service) => [service, services[service]]);
  const filteredServices = {};
  filteredEntries.forEach(([service, byMonth]) => {
    filteredServices[service] = byMonth;
  });

  if (isVolume && (!selectedService || !filteredSet.has(selectedService))) {
    const backendOrder = categories.order && categories.order.length
      ? categories.order
      : Object.keys(services);
    selectedService = backendOrder.find((service) => filteredSet.has(service))
      || filteredServiceNames[0]
      || null;
  }
  const visibleEntries = isVolume
    ? filteredEntries.filter(([service]) => service === selectedService)
    : filteredEntries.filter(([service]) => !hiddenServices.has(service));

  if (typeof Chart !== 'undefined') {
    if (isVolume) {
      categoriesChart = buildVolumeChart(categories, months, units);
    } else if (months.length === 1) {
      categoriesChart = buildDoughnutChart(categories, months, visibleEntries, colors);
    } else {
      categoriesChart = buildStackedChart(categories, months, visibleEntries, colors);
    }
  }

  renderLegend(filteredServices, colors, isVolume);

  const table = document.getElementById('categoriesTable');
  table.innerHTML = isVolume
    ? buildVolumeTable(categories, months, units)
    : buildChargesTable(categories, months, filteredServiceNames);
  fitChart();
}

function fitChart() {
  const box = document.getElementById('categoriesChartBox');
  if (!box) return;
  const card = box.closest('.card');
  const top = box.getBoundingClientRect().top + window.scrollY;
  const bottomGap = 24 + (card ? parseFloat(getComputedStyle(card).paddingBottom) || 0 : 0);
  box.style.height = Math.max(320, window.innerHeight - top - bottomGap) + 'px';
}
window.addEventListener('resize', fitChart);

function renderLegend(services, colors, isVolume) {
  const box = document.getElementById('legend');
  if (!box) return;

  const categories = payload.categories || {};
  const groups = categories.groups && Object.keys(categories.groups).length
    ? categories.groups
    : {'Услуги': Object.keys(services)};
  const groupByService = {};
  for (const [group, names] of Object.entries(groups)) {
    for (const name of names) groupByService[name] = group;
  }

  let html = '';
  let currentGroup = null;
  let groupOpen = false;
  for (const service of Object.keys(services)) {
    const group = groupByService[service] || 'Услуги';
    if (!groupOpen || group !== currentGroup) {
      if (groupOpen) html += '</div>';
      html += '<div class="legend-group"><h4>' + escapeHtml(group) + tipHtml(groupHint(group)) + '</h4>';
      currentGroup = group;
      groupOpen = true;
    }
    const state = isVolume
      ? (service === selectedService ? ' selected' : '')
      : (hiddenServices.has(service) ? ' off' : '');
    const roleLabel = isVolume
      ? 'Выберите услугу для просмотра объёма'
      : 'Нажмите, чтобы скрыть или показать услугу; перетащите, чтобы изменить порядок';
    html += '<div class="legend-item' + state + '" role="button" tabindex="0" data-service="' + encodeURIComponent(service)
      + '" draggable="true" aria-label="' + escapeHtml(service) + '. ' + roleLabel + '.">'
      + '<span class="swatch" style="background:' + colors[service] + '"></span>'
      + '<span class="legend-name">' + escapeHtml(service) + '</span>'
      + tipHtml(serviceTip(service))
      + '<span class="drag-handle" title="Перетащите, чтобы изменить порядок колонок" aria-hidden="true">⠿</span>'
      + '</div>';
  }
  if (groupOpen) html += '</div>';

  const toggle = document.getElementById('toggleAll');
  if (toggle) {
    const names = Object.keys(services);
    const allHidden = names.length > 0 && names.every((name) => hiddenServices.has(name));
    toggle.textContent = allHidden ? 'Показать все' : 'Скрыть все';
  }

  box.innerHTML = html;
  box.querySelectorAll('.legend-tip').forEach((tip) => {
    tip.addEventListener('click', (event) => event.stopPropagation());
    tip.addEventListener('keydown', (event) => event.stopPropagation());
  });
  box.querySelectorAll('.legend-item').forEach((element) => {
    const service = decodeURIComponent(element.dataset.service);
    const toggleService = () => {
      if (suppressLegendClick) return;
      if (isVolume) {
        selectedService = service;
      } else if (hiddenServices.has(service)) {
        hiddenServices.delete(service);
      } else {
        hiddenServices.add(service);
      }
      renderCategories();
    };
    element.addEventListener('click', toggleService);
    element.addEventListener('keydown', (event) => {
      if (event.target !== element) return;
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        toggleService();
      }
    });
    if (!isVolume) {
      element.addEventListener('mouseenter', () => {
        if (draggingService) return;
        box.querySelectorAll('.legend-item.active').forEach((item) => item.classList.remove('active'));
        element.classList.add('active');
        if (!hiddenServices.has(service)) applyHighlight(service);
      });
      element.addEventListener('mouseleave', () => {
        element.classList.remove('active');
        applyHighlight(null);
      });
    }

    element.addEventListener('dragstart', (event) => {
      if (event.target.closest('.legend-tip')) {
        event.preventDefault();
        return;
      }
      draggingService = service;
      suppressLegendClick = true;
      element.classList.add('dragging');
      if (event.dataTransfer) {
        event.dataTransfer.effectAllowed = 'move';
        event.dataTransfer.setData('text/plain', service);
      }
    });
    element.addEventListener('dragend', () => {
      element.classList.remove('dragging');
      clearDropMarkers();
      draggingService = null;
      window.setTimeout(() => {
        suppressLegendClick = false;
      }, 120);
    });
    element.addEventListener('dragover', (event) => {
      if (!draggingService || draggingService === service) return;
      event.preventDefault();
      if (event.dataTransfer) event.dataTransfer.dropEffect = 'move';
      const rect = element.getBoundingClientRect();
      const after = event.clientY > rect.top + rect.height / 2;
      clearDropMarkers();
      element.classList.add(after ? 'drop-after' : 'drop-before');
    });
    element.addEventListener('dragleave', (event) => {
      if (!element.contains(event.relatedTarget)) {
        element.classList.remove('drop-before', 'drop-after');
      }
    });
    element.addEventListener('drop', (event) => {
      event.preventDefault();
      const source = draggingService;
      if (!source || source === service) return;
      const rect = element.getBoundingClientRect();
      const after = event.clientY > rect.top + rect.height / 2;
      displayOrder = reorderService(displayOrder, source, service, after);
      orderCustomized = true;
      writeStoredOrder(displayOrder);
      draggingService = null;
      suppressLegendClick = true;
      clearDropMarkers();
      renderCategories();
      window.setTimeout(() => {
        suppressLegendClick = false;
      }, 120);
    });
  });
}

const reloadButton = document.getElementById('reload');
reloadButton.addEventListener('click', () => {
  reloadButton.classList.add('spinning');
  loadData(true).finally(() => reloadButton.classList.remove('spinning'));
});
document.getElementById('toggleAll').addEventListener('click', () => {
  const services = filteredServiceNames.slice();
  if (!services.length) return;
  const allHidden = services.every((service) => hiddenServices.has(service));
  services.forEach((service) => {
    if (allHidden) {
      hiddenServices.delete(service);
    } else {
      hiddenServices.add(service);
    }
  });
  renderCategories();
});
const resetOrderButton = document.getElementById('resetOrder');
if (resetOrderButton) {
  resetOrderButton.addEventListener('click', () => {
    clearStoredOrder();
    orderCustomized = false;
    displayOrder = defaultServiceOrder((payload && payload.categories) || {});
    if (payload) renderCategories();
  });
}
valueSelect.addEventListener('change', () => loadData(false));
monthsSelect.addEventListener('change', () => loadData(false));
dependencySelect.addEventListener('change', () => {
  if (payload) renderCategories();
});

(async () => {
  try {
    await loadData(false);
  } catch (error) {
    showError(error.message);
  }
})();
