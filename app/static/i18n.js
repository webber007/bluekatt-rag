import {setupMessages} from "./setup-messages.js";
import {proxyMessages} from "./proxy-messages.js";
import {usageMessages} from "./usage-messages.js";
import {memberMessages} from "./member-messages.js";
import {modelMessages} from "./model-messages.js";
import {mailMessages} from "./mail-messages.js";
import {messages} from "./messages.js";
import {translateError} from "./server-errors.js";

const preference = "damiao.language";
function language() {
  // The query parameter also works in a browser with local storage disabled.
  const chosen = new URL(location.href).searchParams.get("lang");
  if (["zh", "en"].includes(chosen)) return chosen;
  try { return localStorage.getItem(preference); }
  catch { return null; }
}
export let isEnglish = language() === "en";
export let locale = isEnglish ? "en" : "zh-CN";
export function setLanguage(value) {
  isEnglish = value === "en";
  locale = isEnglish ? "en" : "zh-CN";
  document.documentElement.lang = locale;
}
export function applyDefaultLanguage(value) {
  setLanguage(language() || value);
}

export function switchLocale() {
  const url = new URL(location.href);
  const next = isEnglish ? "zh" : "en";
  try {
    localStorage.setItem(preference, next);
    url.searchParams.delete("lang");
  } catch { url.searchParams.set("lang", next); }
  location.replace(url.href);
}

export const english = {
  "按 Enter 查找原文":"Press Enter to find passages",
  "输入问题，基于当前知识库获取回答。":"Ask a question about the current library.",
  "上传文档或保存笔记":"Upload documents or save notes",
  "输入关键词，查找知识库中的原文。":"Enter keywords to find source passages.",
  "请联系管理员开通所需权限。":"Ask an admin for access.",
  "当前知识库已切换，请刷新后重试。":"The active library has changed. Reload and try again.",
  "当前模型已停用，请选择其他模型。":"This model is unavailable. Choose another model.",
  "欢迎使用知识库":"Welcome to your library",
  "输入笔记内容":"Write a note",
  "输入检索内容":"Search the library",
  "输入问题":"Ask a question",
  "请等待当前操作完成。":"Wait for the current action to finish.",
  "查看原文":"View source",
  "这段对话属于其他知识库，仅可浏览记录。":"This conversation belongs to another library and is read-only.",
  ...usageMessages, ...proxyMessages, ...setupMessages,
  "简体中文":"简体中文",
  "默认显示语言":"Default language",
  "基于 BluKatt 搭建":"Powered by BluKatt",
  "在新标签页打开 BluKatt 的 GitHub 仓库":"Open BluKatt on GitHub in a new tab",
  "显示底部署名":"Show footer attribution",
  "显示「基于 BluKatt 搭建」和 GitHub 图标。":"Show “Powered by BluKatt” and the GitHub icon.",
  "模型代理":"Model proxy",
  "我的用量":"My usage",
  "用量管理":"Usage controls",
  "Token 余额不足，请联系管理员增加额度。":"Insufficient tokens. Ask your administrator to increase your balance.",
  "个人密钥仅可访问当前知识库，权限不超过你的账号。用量按密钥分别统计。":"Personal keys are limited to this library and your account permissions. Usage is tracked per key.",
  "MCP 需要原文检索权限。写入笔记还需上传权限和写入密钥。":"MCP requires search permission. Saving notes also requires upload permission and a write key.",
  "读写 · 仅限已获授权的操作":"Write · Permitted actions only",
  "问答 · 遵循账号权限":"Chat · Within account permissions",
  ...messages, ...memberMessages, ...modelMessages, ...mailMessages,
  "设置":"Settings",
  "我的账号":"My account",
  "成员权限":"Members & roles",
  "知识库设置":"Libraries",
  "注册与邮件":"Sign-up & email",
  "外观与语言":"Appearance",
  "模型设置":"Models",
  "选择模型":"Choose model",
  "知识库头像":"Library image",
  "上传头像":"Upload image",
  "恢复默认头像":"Reset image",
  "支持 JPG、PNG 和 WebP，最大 2 MB。将自动裁剪为正方形。":"JPG, PNG or WebP, up to 2 MB. Images are cropped to a square.",
  "知识库标题":"Library title",
  "标题和头像会显示在登录页和所有成员的侧栏。标题留空时使用默认名称。":"Everyone sees these on the sign-in page and sidebar. Leave the title blank to use the default.",
  "界面语言":"Language",
  "只影响当前浏览器。":"Applies to this browser only.",
  "所有成员在聊天页使用同一个知识库。切换后，新对话和上传内容都将使用该库。":"Everyone chats with the same library. Switching changes where new chats and uploads go.",
  "当前知识库的内容":"Current library contents",
  " · 文档问答":" · Document chat",
  "请选择不超过 2 MB 的 JPG、PNG 或 WebP 图片。":"Choose a JPG, PNG or WebP image up to 2 MB.",
  "已更新知识库外观。":"Appearance updated.",
  "保存失败，请检查标题和图片后重试。":"Could not save. Check the title and image and try again.",
  "3. 在「设置 → 模型设置」填写所选服务的密钥。发送消息前可以切换可用模型。使用本地 Ollama 无需密钥。点击「清除密钥」仅移除所选服务的浏览器密钥。":"3. Enter your key in Settings → Models. Choose a model next to Send. Ollama works without a key. Clear key removes only the selected provider’s browser key.",
  "5. 管理员在「设置 → 知识库设置」管理知识库。聊天页只能使用当前知识库，点文档名可限定检索范围。":"5. Admins manage libraries in Settings → Libraries. Chat uses the current library. Select a document to narrow your search.",
  "大蓝猫知识库 · 文档问答":"BluKatt-Rag · Document chat",
  "正在连接知识库":"Connecting to the library",
  "用户名":"Username",
  "请填写此项。":"Fill in this field.",
  "密码":"Password",
  "确认密码":"Confirm password",
  "登录":"Sign in",
  "重试":"Try again",
  "请等当前操作完成后再切换语言。":"Wait for the current task to finish before switching languages.",
  "浏览器无法保留草稿，仍要切换语言吗？":"Your browser can’t keep this draft. Switch languages and discard it?",
  "登录大蓝猫知识库":"Sign in to BluKatt-Rag",
  "创建首位管理员":"Create the first admin",
  "使用管理员账号继续":"Use your administrator account to continue.",
  "首次使用，请设置管理知识库的账号。":"Set up your account to manage this library.",
  "创建并登录":"Create account and sign in",
  "至少 10 个字符":"At least 10 characters",
  "2 至 32 个字符":"2 to 32 characters",
  "暂时无法打开知识库":"Can’t open your library",
  "管理账号":"Manage account",
  "账号管理":"Account settings",
  "管理员":"Administrators",
  "普通管理员":"Administrator",
  "主管理员":"Owner",
  " · 当前账号":" · You",
  "添加管理员":"Add admin",
  "移除管理员":"Remove admin",
  "移除":"Remove",
  "移除 {name}":"Remove {name}",
  "修改密码":"Change password",
  "退出登录":"Sign out",
  "管理员可以管理所有知识库、接口密钥和其他管理员。":"All administrators can manage every library, API key and administrator account.",
  "当前密码":"Current password",
  "新密码":"New password",
  "移除「{name}」后，该账号将立即退出登录。共享文档和接口密钥将保留。":"Removing “{name}” will sign them out immediately. Shared documents and API keys will remain.",
  "已移除管理员。":"Administrator removed.",
  "已添加管理员。":"Administrator added.",
  "密码已修改，其他设备需要重新登录。":"Password changed. Sign in again on your other devices.",
  "用户名需为 2 至 32 个字符，可使用文字、数字、点、下划线和连字符。":"Use 2–32 letters, numbers, periods, underscores or hyphens.",
  "密码需为 10 至 128 个字符，不能全为空格。":"Use 10–128 characters with at least one non-space character.",
  "两次输入的密码不一致。":"Passwords don’t match.",
  "用户名或密码错误。":"Incorrect username or password.",
  "当前密码错误。":"Incorrect current password.",
  "该用户名已被使用。":"This username is already in use.",
  "尝试次数过多，请稍等一分钟再试。":"Too many attempts. Try again in a minute.",
  "首位管理员已创建，请登录。":"An administrator already exists. Sign in to continue.",
  "请检查输入内容后重试。":"Check your input and try again.",
  "无法移除主管理员或当前账号。":"You can’t remove the owner or your own account.",
  "该管理员已被移除。":"This administrator has already been removed.",
  "登录已失效，请重新登录。":"Your session has expired. Please sign in again.",
  "无法访问账号数据库，请检查本地数据目录。":"Can’t access the account database. Check your local data folder.",
  "请在本机打开知识库，创建首位管理员。":"Open BluKatt-Rag on localhost to create the first admin.",
  "无法连接知识库，请检查服务后重试。":"Can’t reach the library. Check that the service is running and try again.",

  "收起侧栏":"Collapse sidebar",
  "展开侧栏":"Expand sidebar",
  "关闭侧栏":"Close sidebar",
  "新建对话":"New chat",
  "知识库":"Library",
  "默认知识库":"Default library",
  "上传 TXT 或 Markdown":"Upload TXT or Markdown",
  "或拖放至此，单个文件 ≤ 5 MB":"or drop files here, up to 5 MB each",
  "筛选文档和笔记":"Filter documents and notes",
  "按名称筛选文档和笔记":"Filter documents and notes by name",
  "历史对话":"Chat history",
  "暂无历史对话":"No chats yet",
  "开发接口":"Developer API",
  "使用帮助":"Help",
  "对话模型":"Chat model",
  "API 设置":"API settings",
  "和你的文档聊聊天":"Chat with your documents",
  "上传 TXT 或 Markdown 文档，让 AI 基于原文回答":"Upload TXT or Markdown files to get answers grounded in your documents",
  "总结文档":"Summarize",
  "提取要点":"Key points",
  "对比文档":"Compare",
  "请总结文档的主要内容，并标注信息来源。":"Summarize the documents and cite your sources.",
  "请提取文档要点，按重要程度分条列出。":"Extract the key points from the documents in order of importance.",
  "请对比文档的主要观点，列出共识和差异。":"Compare the documents. Where do they agree and where do they differ?",
  "对话内容":"Conversation",
  "这段对话所属的知识库已删除，仅可浏览记录。":"The library for this chat was deleted. This conversation is read-only. ",
  "输入问题或知识":"Enter a question or note",
  "输入问题，或用「记住：…」保存知识":"Ask a question or type “Remember: …” to save a note",
  "上传 TXT 或 Markdown 文档":"Upload TXT or Markdown files",
  "查原文":"Search",
  "在本地检索，不调用模型":"Search locally without using a model",
  "将输入的文字保存为本地笔记":"Save this text as a local note",
  "存入知识库":"Save note",
  "关闭":"Close",
  "模型服务":"Model provider",
  "模型名称":"Model name",
  "各服务的密钥在此浏览器中分别加密保存。":"Each provider’s key is encrypted and saved in this browser for your account.",
  "服务端已配置默认密钥，网页填写的密钥优先。":"The server has a default key. A key entered here takes precedence.",
  "提问时，问题、近期对话和检索到的片段会发送给所选模型服务。":"Questions, recent messages and retrieved passages go to your selected provider. ",
  "获取 API Key":"Get an API key",
  "清除密钥":"Clear key",
  "取消":"Cancel",
  "连接方式":"Connection type",
  "复制地址":"Copy URL",
  "建议为每个 Agent 单独创建只读密钥，可列出、检索和读取所有知识库的资料。添加笔记需要「全部」权限。Agent 连接时无需网页登录或模型密钥。":"Give each agent a separate read key to list, search and read documents across all libraries. Adding notes requires full access. Agents connect without a browser login or model key.",
  "MCP 客户端":"MCP client",
  "复制配置":"Copy config",
  "将配置合并到客户端的配置文件中。启动客户端前，把接口密钥设为环境变量":"Merge this into your client’s config file. Before starting the client, set your API key in the environment variable",
  "接口文档":"API docs",
  "接口密钥适用于所有知识库。仅向可信应用提供所需的最低权限。":"API keys apply to all libraries. Give trusted apps only the permissions they need.",
  "密钥名称":"Key name",
  "例如，笔记助手":"e.g. Notes assistant",
  "权限":"Permissions",
  "只读 · 浏览和检索":"Read · Browse and search",
  "问答 · 只读和模型问答":"Chat · Read and ask questions",
  "全部 · 含问答、写入和删除":"Full · Chat, write and delete",
  "创建密钥":"Create key",
  "调用模型问答可能产生费用。":"Your model provider may charge for chat requests.",
  "请立即保存密钥，完整内容只显示这一次。":"Save this key now. You won’t see it again.",
  "复制密钥":"Copy key",
  "我已保存":"I’ve saved it",
  "检索当前知识库":"Search this library",
  "复制示例":"Copy example",
  "执行前，请将密钥存入环境变量":"First, set the environment variable",
  "。":".",
  "我的知识库":"My libraries",
  "重新扫描所有知识库的源文件并重建索引":"Rescan source files and rebuild indexes for all libraries",
  "知识库名称":"Library name",
  "例如，工作资料":"e.g. Project notes",
  "查看和编辑":"View and edit",
  "所属知识库":"Library",
  "此内容由旧版检索片段恢复，可能与原文件有差异。请核对后再编辑。":"Recovered from an older index. Check the text before editing as it may differ from the original.",
  "正文":"Text",
  "下载已保存版本":"Download saved version",
  "保存更改":"Save changes",
  "本地检索":"Local search",
  "删除文档？":"Delete document?",
  "松开以上传文档":"Drop to upload",
  "1. 点击「上传 TXT 或 Markdown」或将文件拖入页面。可同时上传多份 .txt、.md 和 .markdown 文档，每份不超过 5 MB。支持 UTF-8、GBK、GB18030 和带 BOM 的 UTF-16 编码。":"1. Select Upload TXT or Markdown or drop files onto the page. Upload multiple .txt, .md or .markdown files up to 5 MB each. Supported encodings include UTF-8, GBK, GB18030 and UTF-16 with a BOM.",
  "2. 在聊天框输入文字后点「存入知识库」，或输入「记住：公司每天上午 9 点上班」按 Enter 保存。Shift + Enter 可换行。笔记会自动索引，保存时不调用对话模型。":"2. Enter text and select Save note, or type “Remember: Work starts at 9 am” and press Enter. Shift + Enter adds a line break. Notes are indexed locally without calling the chat model.",
  "输入「修改：上午 9 点改为上午 10 点」可预览替换。输入「忘掉：上班时间」会列出候选项。只有确认后才会修改或删除。":"Type “Change: 9 am to 10 am” to preview an edit, or “Forget: Work starts” to find items for deletion. Changes require confirmation.",
  "3. 在「API 设置」选择模型服务，填写模型名称及对应密钥并保存。使用本地 Ollama 无需密钥。点击「清除密钥」仅移除所选服务的浏览器密钥。":"3. Open API settings, choose a provider, then enter the model name and key. Local Ollama works without a key. Clear key removes only the selected provider’s key for your account in this browser.",
  "4. 在输入框下方选择检索范围，提问后可点击引用编号查看原文。长文总结采用抽样片段，建议针对具体章节追问。":"4. Choose which files to search below the message box. Select a citation number to read the source. Summaries sample longer files, so ask about specific sections for detail.",
  "5. 点击左侧知识库名称可切换和管理知识库。切换时会开始新对话。点文档名可限定检索范围，点旁边的编辑图标可查看、编辑、移动或下载。":"5. Select a library name in the sidebar to manage or switch libraries. Switching starts a new chat. Select a document to search only that file, or its edit icon to view, edit, move or download it.",
  "源文件保存在本机，索引保存在 Qdrant 数据卷。直接修改本机文件后，在知识库管理中点「重建索引」。历史对话仅存于当前浏览器。":"Files are stored locally and indexed in Qdrant. After editing files on disk, select Rebuild index in My libraries. Chat history is stored only in this browser."
};

export function t(source, params = {}) {
  const text = isEnglish && Object.hasOwn(english, source) ? english[source] : source;
  return text.replace(/\{(\w+)\}/g, (match, key) => Object.hasOwn(params, key) ? params[key] : match);
}

export function displayName(name) {
  if (!isEnglish) return name;
  if (name === "默认知识库") return t(name);
  return name.replace(/^笔记 · /, "Note · ");
}

export function localError(message) {
  return isEnglish ? translateError(message, t) : message;
}

// Translate only the static template, before inserting user or model content.
export function translatePage() {
  document.documentElement.lang = locale;
  if (!isEnglish) return;
  document.querySelector('a[href="/docs"]').href = "/docs/en";
  document.querySelector('a[href="/openapi.json"]').href = "/openapi.en.json";
  const walker = document.createTreeWalker(document.documentElement, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const key = node.data.trim();
    if (Object.hasOwn(english, key)) node.data = node.data.replace(key, () => t(key));
  }
  for (const element of document.querySelectorAll("[title], [placeholder], [aria-label], [data-prompt], [data-empty]")) {
    for (const attr of ["title", "placeholder", "aria-label", "data-prompt", "data-empty"]) {
      if (element.hasAttribute(attr)) element.setAttribute(attr, t(element.getAttribute(attr)));
    }
  }
  for (const button of document.querySelectorAll(".language")) {
    button.querySelector("span").textContent = "简体中文";
    button.title = "切换为简体中文";
    button.setAttribute("aria-label", button.title);
  }
}
