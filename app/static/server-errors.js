// Localize the messages sent by the API without translating filenames or source text.
const errors = {
  "请先切换当前知识库":"Switch to another library first.",
  "不允许跨站请求": "Cross-site requests are blocked.",
  "知识库暂时不可用，请检查 Qdrant 服务。": "The library is unavailable. Check the Qdrant service.",
  "无法读写本地文件，请检查 data 目录权限和可用空间。": "Cannot access local files. Check the data folder permissions and available disk space.",
  "未找到知识库集合，请重启 API 服务。": "The Qdrant collection is missing. Restart the API service.",
  "请在本机网页的「开发接口」中管理密钥。": "Use Developer API in the local app to manage keys.",
  "知识库访问密钥缺失、无效或已撤销": "The developer key is missing, invalid or revoked.",
  "此密钥没有所需权限，请检查开发接口设置。": "This key lacks the required permission. Check Developer API settings.",
  "请勿将知识库访问密钥当作模型密钥。": "Enter an API key from your model provider. Developer keys only work with BlueKatt-Rag.",
  "访问密钥目录不能是符号链接": "The developer key folder cannot be a symbolic link.",
  "访问密钥数据库路径无效": "The developer key database path is invalid.",
  "访问密钥数据库不能是符号链接": "The developer key database cannot be a symbolic link.",
  "密钥名称需为 1 至 48 个字符，不能含有控制字符": "Use 1–48 characters for the key name. Remove any control characters.",
  "密钥权限只能为 read、chat 或 write": "Choose read, chat or write access.",
  "访问密钥不存在或已撤销": "This developer key is missing or has already been revoked.",

  "名称不能为空、以点开头或包含路径与特殊字符": "Enter a name without a leading dot, a path or special characters.",
  "名称过长，请使用较短的名称": "Choose a shorter name.",
  "资料目录不能是符号链接": "The data folder cannot be a symbolic link.",
  "原文件已移动或不可访问，请重建索引": "The source file was moved or is inaccessible. Rebuild the index.",
  "知识库不存在，请刷新页面": "Library not found. Reload the page.",
  "目录清单不能是符号链接": "The catalog cannot be a symbolic link.",
  "未找到已有知识库的源文件目录，请检查 data 挂载或恢复备份": "Source folder missing. Check the data mount or restore a backup.",
  "无法识别的知识库清单，请检查备份": "Unrecognized library catalog. Check your backup.",
  "文档清单 ID 无效": "The catalog contains an invalid document ID.",
  "知识库不存在": "Library not found.",
  "已有同名知识库": "A library with this name already exists.",
  "磁盘已有同名目录，请先重建索引": "A folder with this name already exists on disk. Rebuild the index first.",
  "默认知识库不能删除": "You cannot delete the default library.",
  "请先移动或删除库中的内容": "Move or delete all items in this library first.",
  "目录中仍有文件，请先检查本地目录": "The local folder still contains files. Check it before deleting the library.",
  "所选文档已删除或不属于当前知识库": "The selected document was deleted or belongs to another library.",
  "所选文档已删除，请重新选择。": "The selected document was deleted. Select another document.",
  "文档不存在": "Document not found.",
  "本地文件已发生变化，请先重建索引": "The local file changed. Rebuild the index first.",
  "目标知识库已有同名文件，请修改名称": "A file with this name already exists in the destination library. Choose a different name.",
  "文档已被修改，请重新打开后编辑": "The document changed. Reopen it before editing.",
  "笔记标题须为 1 至 60 字的单行文本": "Use a single line of 1–60 characters for the note title.",
  "目标知识库已有相同内容": "The destination library already contains this content.",
  "该条目已被修改或移动，请刷新后确认删除": "This item changed or moved. Reload the page and confirm deletion again.",
  "扫描时文件发生变化，请重试": "A file changed during the scan. Try again.",
  "旧索引片段缺失，已保留原集合，请核对后重试": "Some passages are missing from the old index. Check the preserved collection and try again.",

  "文件名过长或包含特殊控制字符": "The filename is too long or contains control characters.",
  "每条知识不能超过 4000 字": "Notes can contain up to 4,000 characters.",
  "知识内容含有特殊控制字符，请移除后重试": "Remove the control characters from the note and try again.",
  "请输入要存入知识库的内容": "Enter some text to save to the library.",
  "无法识别文件编码，请另存为 UTF-8 后重试": "Unknown file encoding. Save the file as UTF-8 and try again.",
  "文件含有二进制数据，请上传纯文本或 Markdown 文档": "The file contains binary data. Upload plain text or Markdown.",
  "文件内容为空": "The file is empty.",

  "当前模型服务未配置，请检查模型设置。": "The provider is not configured. Check API settings and the .env file.",
  "模型服务地址已变更，请刷新页面并重新确认 API 设置。": "The provider address changed. Reload the page and review API settings.",
  "请填写有效的模型名称。": "Enter a valid model name.",
  "回答已达到长度上限，请缩小提问范围。": "The reply reached the length limit. Try a more specific question.",
};

// The streaming adapter prefixes each of these messages with the provider name.
const providerErrors = {
  "请求被拒绝，请检查模型名称或缩短问题后重试。": "rejected the request. Check the model name or shorten your question.",
  "身份验证失败，请在 API 设置中检查密钥。": "could not verify the key. Check it in API settings.",
  "账户余额不足，请充值后重试。": "requires more credit. Top up your account and try again.",
  "当前账户无权访问该模型，请检查权限。": "denied access to this model. Check your account permissions.",
  "找不到指定模型或接口，请检查模型名称和服务地址。": "could not find the model or endpoint. Check the model name and provider address.",
  "请求参数有误，请检查模型设置。": "rejected the request parameters. Check the model settings.",
  "请求过于频繁或超出配额，请稍后重试。": "reached a rate or quota limit. Try again later.",
  "服务暂时不可用，请稍后重试。": "is unavailable. Try again later.",
  "未返回有效内容，请重试。": "returned no usable text. Try again.",
  "生成回答时出错，请重试。": "could not generate a reply. Try again.",
  "返回格式异常，请重试。": "returned an unexpected response format. Try again.",
  "未能完成回答，请调整问题后重试。": "could not finish the reply. Rephrase your question and try again.",
  "连接提前结束，回答可能不完整，请重试。": "disconnected early. The reply may be incomplete. Try again.",
  "响应超时，请稍后重试。": "timed out. Try again later.",
};

export function translateError(message, t) {
  if (typeof message !== "string") return message;
  if (Object.hasOwn(errors, message)) return errors[message];

  // A scan warning has the form "filename · reason". Filenames can contain " · ".
  const retry = "请修复后重试：";
  const warning = message.startsWith(retry) ? message.slice(retry.length) : message;
  const split = warning.lastIndexOf(" · ");
  if (split >= 0) {
    const reason = warning.slice(split + 3);
    const translated = Object.hasOwn(errors, reason) ? errors[reason] : t(reason);
    if (translated !== reason) {
      const prefix = warning === message ? "" : "Fix the following issue and try again. ";
      return prefix + warning.slice(0, split + 3) + translated;
    }
  }

  const key = message.match(/^(请先填写|请在设置中填写有效的) (.+) API Key。$/);
  if (key) return `Enter a valid API key for ${t(key[2])} in API settings.`;
  const network = message.match(/^无法连接 (.+)，请检查服务地址和网络后重试。$/);
  if (network) return `Cannot connect to ${t(network[1])}. Check the provider address and your network, then try again.`;
  for (const [suffix, translation] of Object.entries(providerErrors)) {
    if (message.endsWith(" " + suffix)) {
      const provider = message.slice(0, -(suffix.length + 1));
      return `${t(provider)} ${translation}`;
    }
  }
  return t(message);
}
