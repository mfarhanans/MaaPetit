/** Factory for `vi.mock('@/i18n', ...)`: resolves keys against the real zh-CN locale instead of returning bare keys. */
export async function zhCnI18nMock() {
  const { default: zhCN } = await import('../../src/i18n/locales/zh-CN');
  const t = (key: string, options: Record<string, unknown> = {}) => {
    const value = key.split('.').reduce<unknown>((node, part) => (node as Record<string, unknown>)?.[part], zhCN);
    return typeof value === 'string'
      ? value.replace(/\{\{(\w+)\}\}/g, (_, name: string) => String(options[name]))
      : key;
  };
  return { default: { language: 'zh-CN', t } };
}
