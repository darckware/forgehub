import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useCreateAgent, useUpdateAgent, type Agent } from "@/hooks/useAgent";
import { ApiError } from "@/lib/api";

type Props =
  | { agent: Pick<Agent, "id" | "name" | "sex">; onCancel?: never; onCreated?: never }
  | { agent?: never; onCancel: () => void; onCreated: (id: string) => void };

export function AgentIdentityForm({ agent, onCancel, onCreated }: Props) {
  const { t } = useTranslation("agent");
  const create = useCreateAgent();
  const update = useUpdateAgent(agent?.id ?? "");
  const mutation = agent ? update : create;
  const [name, setName] = useState<string>();
  const [sex, setSex] = useState<Agent["sex"]>();
  const draftName = name ?? agent?.name ?? "";
  const draftSex = sex === undefined ? agent?.sex ?? null : sex;
  const changedName = draftName.trim() !== agent?.name;
  const changedSex = draftSex !== (agent?.sex ?? null);
  const canSave = draftName.trim() !== "" && (changedName || changedSex) && !mutation.isPending;

  function reset() {
    setName(undefined);
    setSex(undefined);
  }

  return (
    <Card className="p-4">
      <form className="space-y-3" onSubmit={(event) => {
        event.preventDefault();
        if (!canSave) return;
        if (agent) {
          update.mutate({
            ...(changedName && { name: draftName.trim() }),
            ...(changedSex && { sex: draftSex }),
          }, { onSuccess: reset });
        } else {
          create.mutate({ name: draftName.trim(), sex: draftSex }, { onSuccess: saved => onCreated(saved.id) });
        }
      }}>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="space-y-1 text-sm font-medium">
            <span>{t("identity.name")}</span>
            <Input required maxLength={150} disabled={mutation.isPending} value={draftName}
              onChange={event => { mutation.reset(); setName(event.target.value); }} />
          </label>
          <label className="space-y-1 text-sm font-medium">
            <span>{t("identity.sex")}</span>
            <Select value={draftSex ?? ""} disabled={mutation.isPending} onChange={event => {
              mutation.reset();
              const value = event.target.value;
              setSex(value === "female" || value === "male" ? value : null);
            }}>
              <option value="">{t("identity.unspecified")}</option>
              <option value="female">{t("identity.female")}</option>
              <option value="male">{t("identity.male")}</option>
            </Select>
          </label>
        </div>
        <p className="text-sm text-muted-foreground">{t("identity.hint")}</p>
        {mutation.isError && <p role="alert" className="text-sm text-destructive">
          {t(mutation.error instanceof ApiError && mutation.error.status === 409 ? "identity.conflict" : "identity.error")}
        </p>}
        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" disabled={!canSave}>{t("detail.saveButton")}</Button>
          <Button type="button" variant="outline" disabled={mutation.isPending || (!!agent && !changedName && !changedSex)}
            onClick={() => { mutation.reset(); reset(); onCancel?.(); }}>
            {t("detail.cancelButton")}
          </Button>
          {update.isSuccess && <span role="status" className="text-sm">{t("identity.saved")}</span>}
        </div>
      </form>
    </Card>
  );
}
