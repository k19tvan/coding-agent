import { createContext, useContext } from "react";

export type AccountUser = { id: string; name: string; email: string };
export type Account = { user: AccountUser; signOut: () => Promise<void> };

export const AccountContext = createContext<Account | null>(null);
export const useAccount = () => useContext(AccountContext);

// The non-React API and storage helpers share only the public account id.
// The opaque login session stays in an HttpOnly cookie.
let activeId: string | null = null;
export function setCurrentAccountId(id: string | null) {
  activeId = id;
}
export const currentAccountId = () => activeId;
export const accountStorageKey = (key: string) => activeId ? key + ":" + activeId : key;
