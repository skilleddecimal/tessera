import React from 'react';
import ReactDOMServer from 'react-dom/server';
import sharp from 'sharp';

// Import icon sets from react-icons
import * as FaIcons from 'react-icons/fa';
import * as MdIcons from 'react-icons/md';
import * as HiIcons from 'react-icons/hi';
import * as BsIcons from 'react-icons/bs';

/**
 * Map of supported icon names to their React components.
 * Covers security, networking, cloud, data, business, communication, UI, finance, health, education.
 */
const ICON_MAP: Record<string, React.ComponentType<{ size?: number; color?: string }>> = {
  // Font Awesome Icons (Fa)
  FaShieldAlt: FaIcons.FaShieldAlt,
  FaLock: FaIcons.FaLock,
  FaUnlock: FaIcons.FaUnlock,
  FaUserShield: FaIcons.FaUserShield,
  FaFingerprint: FaIcons.FaFingerprint,
  FaKey: FaIcons.FaKey,
  FaExclamationTriangle: FaIcons.FaExclamationTriangle,
  FaCheckCircle: FaIcons.FaCheckCircle,
  FaTimesCircle: FaIcons.FaTimesCircle,
  FaInfoCircle: FaIcons.FaInfoCircle,
  FaQuestionCircle: FaIcons.FaQuestionCircle,
  FaNetworkWired: FaIcons.FaNetworkWired,
  FaServer: FaIcons.FaServer,
  FaDatabase: FaIcons.FaDatabase,
  FaCloud: FaIcons.FaCloud,
  FaCloudUploadAlt: FaIcons.FaCloudUploadAlt,
  FaCloudDownloadAlt: FaIcons.FaCloudDownloadAlt,
  FaCogs: FaIcons.FaCogs,
  FaCog: FaIcons.FaCog,
  FaRocket: FaIcons.FaRocket,
  FaChartLine: FaIcons.FaChartLine,
  FaChartBar: FaIcons.FaChartBar,
  FaChartPie: FaIcons.FaChartPie,
  FaChartArea: FaIcons.FaChartArea,
  FaDollarSign: FaIcons.FaDollarSign,
  FaPercent: FaIcons.FaPercent,
  FaArrowUp: FaIcons.FaArrowUp,
  FaArrowDown: FaIcons.FaArrowDown,
  FaArrowRight: FaIcons.FaArrowRight,
  FaArrowLeft: FaIcons.FaArrowLeft,
  FaUsers: FaIcons.FaUsers,
  FaUser: FaIcons.FaUser,
  FaUserPlus: FaIcons.FaUserPlus,
  FaUserCheck: FaIcons.FaUserCheck,
  FaEnvelope: FaIcons.FaEnvelope,
  FaPhone: FaIcons.FaPhone,
  FaComments: FaIcons.FaComments,
  FaComment: FaIcons.FaComment,
  FaBullhorn: FaIcons.FaBullhorn,
  FaLightbulb: FaIcons.FaLightbulb,
  FaCheck: FaIcons.FaCheck,
  FaTimes: FaIcons.FaTimes,
  FaPlay: FaIcons.FaPlay,
  FaPause: FaIcons.FaPause,
  FaStop: FaIcons.FaStop,
  FaFlag: FaIcons.FaFlag,
  FaStar: FaIcons.FaStar,
  FaHeart: FaIcons.FaHeart,
  FaThumbsUp: FaIcons.FaThumbsUp,
  FaThumbsDown: FaIcons.FaThumbsDown,
  FaShareAlt: FaIcons.FaShareAlt,
  FaLink: FaIcons.FaLink,
  FaCode: FaIcons.FaCode,
  FaTerminal: FaIcons.FaTerminal,
  FaGitAlt: FaIcons.FaGitAlt,
  FaBug: FaIcons.FaBug,
  FaWrench: FaIcons.FaWrench,
  FaTools: FaIcons.FaTools,
  FaClipboard: FaIcons.FaClipboard,
  FaClipboardCheck: FaIcons.FaClipboardCheck,
  FaClipboardList: FaIcons.FaClipboardList,
  FaFileAlt: FaIcons.FaFileAlt,
  FaFolder: FaIcons.FaFolder,
  FaFolderOpen: FaIcons.FaFolderOpen,
  FaSearch: FaIcons.FaSearch,
  FaFilter: FaIcons.FaFilter,
  FaSort: FaIcons.FaSort,
  FaEye: FaIcons.FaEye,
  FaEyeSlash: FaIcons.FaEyeSlash,
  FaClock: FaIcons.FaClock,
  FaCalendar: FaIcons.FaCalendar,
  FaCalendarAlt: FaIcons.FaCalendarAlt,
  FaMapMarkerAlt: FaIcons.FaMapMarkerAlt,
  FaGlobe: FaIcons.FaGlobe,
  FaBuilding: FaIcons.FaBuilding,
  FaIndustry: FaIcons.FaIndustry,
  FaHandshake: FaIcons.FaHandshake,
  FaBriefcase: FaIcons.FaBriefcase,
  FaGraduationCap: FaIcons.FaGraduationCap,
  FaBook: FaIcons.FaBook,
  FaBookOpen: FaIcons.FaBookOpen,
  FaHospital: FaIcons.FaHospital,
  FaHeartbeat: FaIcons.FaHeartbeat,
  FaMedkit: FaIcons.FaMedkit,
  FaBalanceScale: FaIcons.FaBalanceScale,
  FaGavel: FaIcons.FaGavel,
  FaCircle: FaIcons.FaCircle,
  FaSquare: FaIcons.FaSquare,
  FaMinus: FaIcons.FaMinus,
  FaPlus: FaIcons.FaPlus,
  FaMicrochip: FaIcons.FaMicrochip,
  FaMemory: FaIcons.FaMemory,
  FaHdd: FaIcons.FaHdd,
  FaWifi: FaIcons.FaWifi,
  FaBolt: FaIcons.FaBolt,
  FaBatteryFull: FaIcons.FaBatteryFull,
  FaSyncAlt: FaIcons.FaSyncAlt,
  FaRedo: FaIcons.FaRedo,
  FaUndo: FaIcons.FaUndo,
  FaDownload: FaIcons.FaDownload,
  FaUpload: FaIcons.FaUpload,
  FaPrint: FaIcons.FaPrint,
  FaSave: FaIcons.FaSave,
  FaTrash: FaIcons.FaTrash,
  FaEdit: FaIcons.FaEdit,
  FaCopy: FaIcons.FaCopy,
  FaPaste: FaIcons.FaPaste,
  FaCut: FaIcons.FaCut,
  FaProjectDiagram: FaIcons.FaProjectDiagram,
  FaPlug: FaIcons.FaPlug,
  FaMagic: FaIcons.FaMagic,
  FaStream: FaIcons.FaStream,
  FaLayerGroup: FaIcons.FaLayerGroup,
  FaSitemap: FaIcons.FaSitemap,
  FaRandom: FaIcons.FaRandom,
  FaExchangeAlt: FaIcons.FaExchangeAlt,
  FaCompressArrowsAlt: FaIcons.FaCompressArrowsAlt,
  FaExpandArrowsAlt: FaIcons.FaExpandArrowsAlt,
  FaTachometerAlt: FaIcons.FaTachometerAlt,
  FaBrain: FaIcons.FaBrain,
  FaRobot: FaIcons.FaRobot,
  FaCubes: FaIcons.FaCubes,
  FaWindowRestore: FaIcons.FaWindowRestore,
  FaTasks: FaIcons.FaTasks,
  FaListAlt: FaIcons.FaListAlt,
  FaTable: FaIcons.FaTable,
  FaColumns: FaIcons.FaColumns,

  // Material Design Icons (Md)
  MdSecurity: MdIcons.MdSecurity,
  MdVerifiedUser: MdIcons.MdVerifiedUser,
  MdDashboard: MdIcons.MdDashboard,
  MdAnalytics: MdIcons.MdAnalytics,
  MdTrendingUp: MdIcons.MdTrendingUp,
  MdTrendingDown: MdIcons.MdTrendingDown,
  MdSpeed: MdIcons.MdSpeed,
  MdTimer: MdIcons.MdTimer,
  MdNotifications: MdIcons.MdNotifications,
  MdSettings: MdIcons.MdSettings,
  MdAutorenew: MdIcons.MdAutorenew,

  // Heroicons (Hi)
  HiShieldCheck: HiIcons.HiShieldCheck,
  HiLightningBolt: HiIcons.HiLightningBolt,
  HiCube: HiIcons.HiCube,
  HiChip: HiIcons.HiChip,
  HiPuzzle: HiIcons.HiPuzzle,
  HiTemplate: HiIcons.HiTemplate,
  HiViewGrid: HiIcons.HiViewGrid,
  HiCollection: HiIcons.HiCollection,

  // Bootstrap Icons (Bs)
  BsShieldCheck: BsIcons.BsShieldCheck,
  BsGraphUp: BsIcons.BsGraphUp,
  BsGear: BsIcons.BsGear,
  BsLightning: BsIcons.BsLightning,
  BsBarChart: BsIcons.BsBarChart,
  BsPieChart: BsIcons.BsPieChart,
};

/**
 * Semantic name mapping: human-readable names to actual icon component names.
 * This allows templates to use intuitive names like 'chart-bar' instead of 'FaChartBar'.
 */
const SEMANTIC_ICON_MAP: Record<string, string> = {
  // Charts & Data
  'chart-bar': 'FaChartBar',
  'chart-line': 'FaChartLine',
  'chart-pie': 'FaChartPie',
  'chart-area': 'FaChartArea',
  'bar-chart': 'FaChartBar',
  'line-chart': 'FaChartLine',
  'pie-chart': 'FaChartPie',
  'analytics': 'MdAnalytics',
  'dashboard': 'MdDashboard',
  'trending-up': 'MdTrendingUp',
  'trending-down': 'MdTrendingDown',
  'graph': 'BsGraphUp',

  // Communication
  'message': 'FaComment',
  'message-circle': 'FaComments',
  'chat': 'FaComments',
  'comments': 'FaComments',
  'email': 'FaEnvelope',
  'mail': 'FaEnvelope',
  'phone': 'FaPhone',
  'bell': 'MdNotifications',
  'notification': 'MdNotifications',
  'bullhorn': 'FaBullhorn',
  'megaphone': 'FaBullhorn',

  // Files & Documents
  'file': 'FaFileAlt',
  'file-text': 'FaFileAlt',
  'document': 'FaFileAlt',
  'folder': 'FaFolder',
  'folder-open': 'FaFolderOpen',
  'clipboard': 'FaClipboard',
  'clipboard-check': 'FaClipboardCheck',
  'clipboard-list': 'FaClipboardList',
  'book': 'FaBook',
  'book-open': 'FaBookOpen',

  // Database & Infrastructure
  'database': 'FaDatabase',
  'server': 'FaServer',
  'cloud': 'FaCloud',
  'cloud-upload': 'FaCloudUploadAlt',
  'cloud-download': 'FaCloudDownloadAlt',
  'network': 'FaNetworkWired',
  'wifi': 'FaWifi',
  'chip': 'HiChip',
  'cpu': 'FaMicrochip',
  'memory': 'FaMemory',
  'hdd': 'FaHdd',
  'storage': 'FaHdd',

  // Users & People
  'users': 'FaUsers',
  'user': 'FaUser',
  'user-plus': 'FaUserPlus',
  'user-check': 'FaUserCheck',
  'team': 'FaUsers',
  'people': 'FaUsers',
  'person': 'FaUser',

  // Security
  'shield': 'FaShieldAlt',
  'lock': 'FaLock',
  'unlock': 'FaUnlock',
  'key': 'FaKey',
  'fingerprint': 'FaFingerprint',
  'security': 'MdSecurity',
  'verified': 'MdVerifiedUser',

  // Status & Feedback
  'check': 'FaCheck',
  'check-circle': 'FaCheckCircle',
  'times': 'FaTimes',
  'times-circle': 'FaTimesCircle',
  'x': 'FaTimes',
  'x-circle': 'FaTimesCircle',
  'warning': 'FaExclamationTriangle',
  'alert': 'FaExclamationTriangle',
  'info': 'FaInfoCircle',
  'question': 'FaQuestionCircle',
  'help': 'FaQuestionCircle',

  // Actions
  'play': 'FaPlay',
  'pause': 'FaPause',
  'stop': 'FaStop',
  'rocket': 'FaRocket',
  'launch': 'FaRocket',
  'bolt': 'FaBolt',
  'lightning': 'HiLightningBolt',
  'zap': 'FaBolt',
  'sync': 'FaSyncAlt',
  'refresh': 'FaSyncAlt',
  'reload': 'FaRedo',
  'undo': 'FaUndo',
  'download': 'FaDownload',
  'upload': 'FaUpload',
  'link': 'FaLink',
  'share': 'FaShareAlt',

  // Settings & Tools
  'settings': 'MdSettings',
  'cog': 'FaCog',
  'cogs': 'FaCogs',
  'gear': 'BsGear',
  'wrench': 'FaWrench',
  'tools': 'FaTools',
  'code': 'FaCode',
  'terminal': 'FaTerminal',
  'bug': 'FaBug',

  // Business & Finance
  'dollar': 'FaDollarSign',
  'money': 'FaDollarSign',
  'percent': 'FaPercent',
  'briefcase': 'FaBriefcase',
  'building': 'FaBuilding',
  'industry': 'FaIndustry',
  'handshake': 'FaHandshake',
  'balance': 'FaBalanceScale',
  'gavel': 'FaGavel',

  // Arrows & Navigation
  'arrow-up': 'FaArrowUp',
  'arrow-down': 'FaArrowDown',
  'arrow-left': 'FaArrowLeft',
  'arrow-right': 'FaArrowRight',

  // UI Elements
  'search': 'FaSearch',
  'filter': 'FaFilter',
  'sort': 'FaSort',
  'eye': 'FaEye',
  'eye-off': 'FaEyeSlash',
  'edit': 'FaEdit',
  'trash': 'FaTrash',
  'delete': 'FaTrash',
  'copy': 'FaCopy',
  'paste': 'FaPaste',
  'save': 'FaSave',
  'print': 'FaPrint',

  // Time & Date
  'clock': 'FaClock',
  'time': 'FaClock',
  'timer': 'MdTimer',
  'calendar': 'FaCalendar',
  'calendar-alt': 'FaCalendarAlt',

  // Location
  'location': 'FaMapMarkerAlt',
  'map-pin': 'FaMapMarkerAlt',
  'globe': 'FaGlobe',
  'world': 'FaGlobe',

  // Education & Learning
  'graduation': 'FaGraduationCap',
  'education': 'FaGraduationCap',

  // Health
  'hospital': 'FaHospital',
  'heartbeat': 'FaHeartbeat',
  'health': 'FaHeartbeat',
  'medkit': 'FaMedkit',

  // Misc
  'lightbulb': 'FaLightbulb',
  'idea': 'FaLightbulb',
  'flag': 'FaFlag',
  'star': 'FaStar',
  'heart': 'FaHeart',
  'thumbs-up': 'FaThumbsUp',
  'thumbs-down': 'FaThumbsDown',
  'like': 'FaThumbsUp',
  'dislike': 'FaThumbsDown',
  'circle': 'FaCircle',
  'square': 'FaSquare',
  'plus': 'FaPlus',
  'minus': 'FaMinus',
  'add': 'FaPlus',
  'remove': 'FaMinus',

  // Grid & Layout
  'grid': 'HiViewGrid',
  'template': 'HiTemplate',
  'puzzle': 'HiPuzzle',
  'collection': 'HiCollection',
  'cube': 'HiCube',
  'box': 'HiCube',

  // AI & Automation
  'ai': 'FaBrain',
  'brain': 'FaBrain',
  'robot': 'FaRobot',
  'automation': 'FaRobot',
  'magic': 'FaMagic',
  'wand': 'FaMagic',

  // Diagrams & Flow
  'diagram': 'FaProjectDiagram',
  'flow': 'FaStream',
  'stream': 'FaStream',
  'sitemap': 'FaSitemap',
  'hierarchy': 'FaSitemap',
  'layers': 'FaLayerGroup',
  'stack': 'FaLayerGroup',
  'cubes': 'FaCubes',
  'blocks': 'FaCubes',

  // Connections
  'plug': 'FaPlug',
  'connect': 'FaPlug',
  'integration': 'FaPlug',
  'random': 'FaRandom',
  'shuffle': 'FaRandom',
  'exchange': 'FaExchangeAlt',
  'swap': 'FaExchangeAlt',

  // Performance
  'speedometer': 'FaTachometerAlt',
  'speed': 'MdSpeed',
  'performance': 'FaTachometerAlt',

  // Tasks & Lists
  'tasks': 'FaTasks',
  'checklist': 'FaTasks',
  'list': 'FaListAlt',
  'list-alt': 'FaListAlt',
  'table': 'FaTable',
  'columns': 'FaColumns',
  'windows': 'FaWindowRestore',
};

/**
 * Resolve an icon name to a component name.
 * Accepts both semantic names (chart-bar) and direct names (FaChartBar).
 */
function resolveIconName(name: string): string {
  // First check if it's a semantic name
  if (SEMANTIC_ICON_MAP[name]) {
    return SEMANTIC_ICON_MAP[name];
  }
  // Otherwise return as-is (might be a direct component name)
  return name;
}

/**
 * Cache for rendered icons to avoid redundant processing.
 */
const iconCache = new Map<string, string>();

/**
 * Generate a cache key for an icon.
 */
function getCacheKey(name: string, color: string, size: number): string {
  return `${name}_${color}_${size}`;
}

/**
 * Render a react-icon to SVG string.
 */
function renderIconToSvg(
  IconComponent: React.ComponentType<{ size?: number; color?: string }>,
  color: string,
  size: number
): string {
  const element = React.createElement(IconComponent, {
    size,
    color: `#${color}`,
  });

  const svgString = ReactDOMServer.renderToStaticMarkup(element);

  // Ensure the SVG has proper dimensions and viewBox
  const wrappedSvg = svgString.includes('viewBox')
    ? svgString
    : svgString.replace(
        '<svg',
        `<svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}"`
      );

  return wrappedSvg;
}

/**
 * Convert SVG to PNG base64 using sharp.
 */
async function svgToPngBase64(svgString: string, size: number): Promise<string> {
  const svgBuffer = Buffer.from(svgString);

  const pngBuffer = await sharp(svgBuffer)
    .resize(size, size)
    .png()
    .toBuffer();

  return `image/png;base64,${pngBuffer.toString('base64')}`;
}

/**
 * Render an icon to PNG base64.
 *
 * @param iconName - Name of the icon (e.g., 'FaShieldAlt')
 * @param color - Hex color without # (e.g., 'FFFFFF')
 * @param size - Size in pixels for rasterization (default: 256)
 * @returns Base64 data URI string
 */
export async function renderIcon(
  iconName: string,
  color: string,
  size: number = 256
): Promise<string> {
  // Resolve semantic name to component name
  const resolvedName = resolveIconName(iconName);

  // Get icon component
  const IconComponent = ICON_MAP[resolvedName];

  if (!IconComponent) {
    // Fallback to FaCircle if icon not found
    console.warn(`Icon not found: ${iconName} (resolved: ${resolvedName}), using FaCircle as fallback`);
    return renderIcon('FaCircle', color, size);
  }

  // Render to SVG
  const svgString = renderIconToSvg(IconComponent, color, size);

  // Convert to PNG base64
  return svgToPngBase64(svgString, size);
}

/**
 * Get an icon with caching.
 *
 * @param name - Icon name
 * @param color - Hex color without #
 * @param size - Size in pixels (default: 256)
 * @returns Cached or freshly rendered base64 data URI
 */
export async function getIcon(
  name: string,
  color: string,
  size: number = 256
): Promise<string> {
  const key = getCacheKey(name, color, size);

  if (!iconCache.has(key)) {
    const rendered = await renderIcon(name, color, size);
    iconCache.set(key, rendered);
  }

  return iconCache.get(key)!;
}

/**
 * Clear the icon cache.
 */
export function clearIconCache(): void {
  iconCache.clear();
}

/**
 * Get current cache size.
 */
export function getIconCacheSize(): number {
  return iconCache.size;
}

/**
 * Check if an icon name is supported.
 */
export function isIconSupported(name: string): boolean {
  return name in ICON_MAP;
}

/**
 * Get list of all supported icon names.
 */
export function getSupportedIcons(): string[] {
  return Object.keys(ICON_MAP);
}

/**
 * Get icon by category.
 */
export const ICON_CATEGORIES = {
  security: [
    'FaShieldAlt', 'FaLock', 'FaUnlock', 'FaUserShield', 'FaFingerprint',
    'FaKey', 'MdSecurity', 'MdVerifiedUser', 'HiShieldCheck', 'BsShieldCheck',
  ],
  charts: [
    'FaChartLine', 'FaChartBar', 'FaChartPie', 'FaChartArea',
    'MdAnalytics', 'MdTrendingUp', 'BsGraphUp', 'BsBarChart', 'BsPieChart',
  ],
  status: [
    'FaCheckCircle', 'FaTimesCircle', 'FaExclamationTriangle',
    'FaInfoCircle', 'FaQuestionCircle', 'FaCheck', 'FaTimes',
  ],
  infrastructure: [
    'FaServer', 'FaDatabase', 'FaCloud', 'FaNetworkWired',
    'FaMicrochip', 'FaMemory', 'FaHdd', 'HiChip', 'HiCube',
  ],
  business: [
    'FaUsers', 'FaBuilding', 'FaBriefcase', 'FaHandshake',
    'FaDollarSign', 'FaBalanceScale', 'FaIndustry',
  ],
  communication: [
    'FaEnvelope', 'FaPhone', 'FaComments', 'FaComment',
    'FaBullhorn', 'FaShareAlt', 'MdNotifications',
  ],
  actions: [
    'FaPlay', 'FaPause', 'FaStop', 'FaRocket', 'FaBolt',
    'FaSyncAlt', 'FaDownload', 'FaUpload', 'HiLightningBolt',
  ],
  tools: [
    'FaCogs', 'FaCog', 'FaWrench', 'FaTools', 'FaCode',
    'FaTerminal', 'MdSettings', 'BsGear',
  ],
} as const;
