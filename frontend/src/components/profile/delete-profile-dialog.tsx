"use client";

import type { Profile } from "@/types";
import { deleteProfile } from "@/lib/api";
import { toast } from "sonner";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { useT } from "@/lib/i18n";

interface DeleteProfileDialogProps {
  profile: Profile;
  cardCount: number;
  open: boolean;
  onClose: () => void;
  onDeleted: () => void;
}

export function DeleteProfileDialog({
  profile,
  cardCount,
  open,
  onClose,
  onDeleted,
}: DeleteProfileDialogProps) {
  const t = useT();
  const handleDelete = async () => {
    try {
      await deleteProfile(profile.id);
      onDeleted();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : t("Failed to delete profile"));
    }
  };

  // ConfirmDialog rather than a hand-rolled Dialog on purpose: it refuses Esc
  // and overlay clicks while the confirm is in flight. Dismissing mid-delete
  // routed to onClose instead of onDeleted, which left selectedProfileId
  // pointing at a profile the server had already removed and skipped the
  // refresh — every subsequent request then scoped to a dead id.
  return (
    <ConfirmDialog
      open={open}
      onOpenChange={(v) => !v && onClose()}
      title={t("Delete Profile")}
      description={
        cardCount > 0
          ? cardCount === 1
            ? t("This will permanently delete \"{name}\" and all {n} card with their events. Its bank accounts are deleted too, and any connected bank is disconnected.", { name: profile.name, n: cardCount })
            : t("This will permanently delete \"{name}\" and all {n} cards with their events. Its bank accounts are deleted too, and any connected bank is disconnected.", { name: profile.name, n: cardCount })
          : t("Delete the profile \"{name}\"? Its bank accounts are deleted too, and any connected bank is disconnected.", { name: profile.name })
      }
      confirmLabel={t("Delete")}
      pendingLabel={t("Deleting…")}
      variant="destructive"
      onConfirm={handleDelete}
    />
  );
}
