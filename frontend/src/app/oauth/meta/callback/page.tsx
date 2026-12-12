"use client";

import React, { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  AlertTriangle,
  CheckCircle2,
  Instagram,
  Loader2,
  Sparkles,
} from "lucide-react";
import { ApiClientError, playmaticApi } from "@/lib/api";
import type {
  DiscoveredMetaAssetDTO,
  MetaOAuthExchangeResponse,
} from "@/types/api";
import { Button } from "@/components/ui/Button";

function MetaOAuthCallbackContent() {
  const searchParams = useSearchParams();
  const [status, setStatus] = useState<
    "EXCHANGING" | "SELECT_ASSET" | "LINKED" | "ERROR"
  >("EXCHANGING");
  const [result, setResult] = useState<MetaOAuthExchangeResponse | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [isBindingAsset, setIsBindingAsset] = useState<boolean>(false);

  const stateParam = searchParams.get("state") || "";
  const codeParam = searchParams.get("code") || "";
  const errorReason =
    searchParams.get("error_description") ||
    searchParams.get("error_message") ||
    searchParams.get("error");

  useEffect(() => {
    if (errorReason) {
      setStatus("ERROR");
      setErrorMsg(`Autorización cancelada o rechazada en Meta: ${errorReason}`);
      return;
    }

    if (!stateParam) {
      setStatus("ERROR");
      setErrorMsg("Falta el parámetro de seguridad state en la respuesta OAuth.");
      return;
    }

    const redirectUri =
      typeof window !== "undefined"
        ? `${window.location.origin}/oauth/meta/callback`
        : "";

    let fragmentToken: string | null = null;
    if (typeof window !== "undefined" && window.location.hash) {
      const hashParams = new URLSearchParams(
        window.location.hash.replace(/^#/, "")
      );
      fragmentToken = hashParams.get("access_token");
    }

    if (!codeParam && !fragmentToken) {
      setStatus("ERROR");
      setErrorMsg("No se recibió código de autorización desde Meta.");
      return;
    }

    let cancelled = false;
    (async () => {
      try {
        const res = await playmaticApi.clients.exchangeMetaOAuthCode({
          state: stateParam,
          code: codeParam || null,
          access_token: fragmentToken,
          redirect_uri: redirectUri,
        });
        if (cancelled) return;
        setResult(res);
        if (res.linked) {
          setStatus("LINKED");
          if (typeof window !== "undefined" && window.opener) {
            window.opener.postMessage(
              {
                type: "PLAYMATIC_META_OAUTH_SUCCESS",
                tenantId: res.tenant_id,
                channel: res.linked_channel,
              },
              "*"
            );
          }
        } else if (res.assets.length > 0) {
          setStatus("SELECT_ASSET");
        } else {
          setStatus("ERROR");
          setErrorMsg(res.message);
        }
      } catch (err) {
        if (cancelled) return;
        setStatus("ERROR");
        if (err instanceof ApiClientError) {
          setErrorMsg(err.message);
        } else {
          setErrorMsg(
            "Error al vincular la cuenta de Instagram con Playmatic."
          );
        }
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [codeParam, errorReason, stateParam]);

  const handleSelectAsset = async (asset: DiscoveredMetaAssetDTO) => {
    if (!result) return;
    setIsBindingAsset(true);
    setErrorMsg(null);
    try {
      const res = await playmaticApi.clients.exchangeMetaOAuthCode({
        state: stateParam,
        access_token: result.exchanged_token || asset.page_access_token,
        selected_page_id: asset.page_id,
      });
      setResult(res);
      if (res.linked) {
        setStatus("LINKED");
        if (typeof window !== "undefined" && window.opener) {
          window.opener.postMessage(
            {
              type: "PLAYMATIC_META_OAUTH_SUCCESS",
              tenantId: res.tenant_id,
              channel: res.linked_channel,
            },
            "*"
          );
        }
      }
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMsg(err.message);
      } else {
        setErrorMsg("No se pudo vincular la cuenta seleccionada.");
      }
    } finally {
      setIsBindingAsset(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#08090c] p-6 text-white">
      <div className="playmatic-glass w-full max-w-lg rounded-2xl border border-white/10 p-6 shadow-2xl">
        {status === "EXCHANGING" && (
          <div className="flex flex-col items-center py-8 text-center">
            <Loader2 className="h-10 w-10 animate-spin text-[#00f2fe]" />
            <h1 className="mt-4 font-display text-lg font-bold uppercase tracking-wider text-white">
              Conectando Instagram con Playmatic...
            </h1>
            <p className="mt-1.5 text-xs text-zinc-400">
              Canjeando autorización de Meta, obteniendo token permanente y
              activando el webhook del restaurante.
            </p>
          </div>
        )}

        {status === "SELECT_ASSET" && result && (
          <div className="space-y-4">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-pink-500/15 text-pink-400">
                <Instagram className="h-5 w-5" />
              </div>
              <div>
                <h1 className="font-display text-base font-bold uppercase tracking-wider text-white">
                  Selecciona la Cuenta para {result.tenant_name}
                </h1>
                <p className="text-xs text-zinc-400">{result.message}</p>
              </div>
            </div>

            {errorMsg && (
              <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-300">
                {errorMsg}
              </div>
            )}

            <div className="space-y-2 pt-2">
              {result.assets.map((asset) => (
                <button
                  key={asset.page_id}
                  type="button"
                  disabled={isBindingAsset}
                  onClick={() => handleSelectAsset(asset)}
                  className="flex w-full items-center justify-between rounded-xl border border-white/10 bg-[#121316] px-4 py-3 text-left transition-all hover:border-[#00f2fe]/60 hover:bg-[#00f2fe]/5"
                >
                  <div>
                    <p className="text-sm font-bold text-white">
                      {asset.page_name}
                    </p>
                    <p className="text-xs text-[#00f2fe]">
                      {asset.instagram_username || "Instagram Business"} · ID:{" "}
                      {asset.instagram_business_account_id || asset.page_id}
                    </p>
                  </div>
                  <span className="rounded-lg bg-[#00f2fe]/15 px-3 py-1 text-xs font-semibold text-[#00f2fe]">
                    Conectar
                  </span>
                </button>
              ))}
            </div>
          </div>
        )}

        {status === "LINKED" && result && (
          <div className="flex flex-col items-center py-6 text-center space-y-4">
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl border border-emerald-500/40 bg-emerald-500/15 text-emerald-400">
              <CheckCircle2 className="h-8 w-8" />
            </div>
            <div>
              <h1 className="font-display text-lg font-extrabold uppercase tracking-wider text-white">
                ¡Cuenta Conectada con Éxito!
              </h1>
              <p className="mt-1 text-xs text-zinc-300">
                {result.message}
              </p>
            </div>

            {result.linked_channel && (
              <div className="w-full rounded-xl border border-white/10 bg-[#121316] p-3.5 text-left font-mono text-xs">
                <p className="text-zinc-400">
                  Restaurante:{" "}
                  <strong className="text-white">{result.tenant_name}</strong>
                </p>
                <p className="mt-1 text-zinc-400">
                  Cuenta Instagram:{" "}
                  <strong className="text-[#00f2fe]">
                    {result.linked_channel.display_identifier}
                  </strong>
                </p>
                <p className="mt-1 text-zinc-400">
                  ID Meta:{" "}
                  <strong className="text-emerald-300">
                    {result.linked_channel.external_account_id}
                  </strong>
                </p>
              </div>
            )}

            <Button
              variant="primary"
              size="md"
              onClick={() => {
                if (typeof window !== "undefined") {
                  if (window.opener) {
                    window.close();
                  } else {
                    window.location.href = "/dashboard/settings";
                  }
                }
              }}
            >
              Cerrar y Volver al Panel
            </Button>
          </div>
        )}

        {status === "ERROR" && (
          <div className="flex flex-col items-center py-6 text-center space-y-4">
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl border border-rose-500/40 bg-rose-500/15 text-rose-400">
              <AlertTriangle className="h-6 w-6" />
            </div>
            <div>
              <h1 className="font-display text-base font-bold uppercase tracking-wider text-white">
                No se pudo completar la vinculación OAuth
              </h1>
              <p className="mt-1.5 text-xs text-rose-300">{errorMsg}</p>
            </div>
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                if (typeof window !== "undefined") {
                  if (window.opener) {
                    window.close();
                  } else {
                    window.location.href = "/admin/clients";
                  }
                }
              }}
            >
              Cerrar ventana
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}

export default function MetaOAuthCallbackPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-[#08090c] text-white">
          <Loader2 className="h-8 w-8 animate-spin text-[#00f2fe]" />
        </div>
      }
    >
      <MetaOAuthCallbackContent />
    </Suspense>
  );
}
