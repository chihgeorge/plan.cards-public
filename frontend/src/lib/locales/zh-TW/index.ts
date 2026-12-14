import { admin } from "./admin";
import { authOnboarding } from "./auth-onboarding";
import { cardDetail } from "./card-detail";
import { cardDetailSections } from "./card-detail-sections";
import { cards } from "./cards";
import { connectors } from "./connectors";
import { dashboard } from "./dashboard";
import { layout } from "./layout";
import { vaultBank } from "./vault-bank";

// One file per area so the translations can be edited without merge conflicts.
// A key in two files must have the same text (the dictionary test checks).
export const parts = { layout, dashboard, cards, cardDetail, cardDetailSections, vaultBank, admin, authOnboarding, connectors };

export const zhTW: Record<string, string> = Object.assign({}, ...Object.values(parts));
