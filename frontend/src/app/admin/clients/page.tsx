"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowRightCircle,
  Building2,
  Check,
  CheckCircle2,
  Copy,
  ExternalLink,
  Instagram,
  KeyRound,
  Link2,
  Loader2,
  Lock,
  Mail,
  MessageCircle,
  Plus,
  Power,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Store,
  Trash2,
  UserCheck,
  UserPlus,
  Users,
} from "lucide-react";
import { ApiClientError, playmaticApi } from "@/lib/api";
import { useDashboardContext } from "@/lib/dashboardContext";
import type {
  ChannelType,
  ClientTenantSummaryDTO,
  ClientUserItemDTO,
  DiscoveredMetaAssetDTO,
} from "@/types/api";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Modal } from "@/components/ui/Modal";

function generateRandomPassword(): string {
  const chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789";
  let pass = "Playmatic-";
  for (let i = 0; i < 6; i++) {
    pass += chars.charAt(Math.floor(Math.random() * chars.length));
  }
  return `${pass}!`;
}

export default function ClientsAdminPage() {
  const router = useRouter();
  const { tenant: activeTenant, refreshTenant } = useDashboardContext();

  const [clients, setClients] = useState<ClientTenantSummaryDTO[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [switchingTenantId, setSwitchingTenantId] = useState<string | null>(
    null
  );

  // Copy credentials feedback banner
  const [issuedCredentialsBanner, setIssuedCredentialsBanner] = useState<{
    restaurantName: string;
    email: string;
    password: string;
  } | null>(null);
  const [copiedBanner, setCopiedBanner] = useState<boolean>(false);

  // 1. Modal: Dar de Alta Nuevo Cliente (Restaurante + Usuario + Meta opcional)
  const [isCreateModalOpen, setIsCreateModalOpen] = useState<boolean>(false);
  const [newRestName, setNewRestName] = useState<string>("");
  const [newRestPhone, setNewRestPhone] = useState<string>("+34 ");
  const [newRestMaxPax, setNewRestMaxPax] = useState<number>(60);
  const [seedDefaults, setSeedDefaults] = useState<boolean>(true);

  const [ownerFullName, setOwnerFullName] = useState<string>("");
  const [ownerEmail, setOwnerEmail] = useState<string>("");
  const [ownerPassword, setOwnerPassword] = useState<string>(() =>
    generateRandomPassword()
  );

  const [bindMetaNow, setBindMetaNow] = useState<boolean>(false);
  const [createUseMasterToken, setCreateUseMasterToken] =
    useState<boolean>(true);
  const [metaChannelType, setMetaChannelType] =
    useState<ChannelType>("INSTAGRAM");
  const [metaDisplayHandle, setMetaDisplayHandle] = useState<string>("@");
  const [metaExternalAccountId, setMetaExternalAccountId] =
    useState<string>("");
  const [metaPhoneNumberId, setMetaPhoneNumberId] = useState<string>("");
  const [metaAccessToken, setMetaAccessToken] = useState<string>("");

  const [isSubmittingCreate, setIsSubmittingCreate] = useState<boolean>(false);
  const [createModalError, setCreateModalError] = useState<string | null>(null);

  // 2. Modal: Gestionar Usuario y Contraseña de un Restaurante Existente
  const [credentialsTargetClient, setCredentialsTargetClient] =
    useState<ClientTenantSummaryDTO | null>(null);
  const [selectedExistingUserId, setSelectedExistingUserId] =
    useState<string>("");
  const [credFullName, setCredFullName] = useState<string>("");
  const [credEmail, setCredEmail] = useState<string>("");
  const [credPassword, setCredPassword] = useState<string>("");
  const [isSavingCredentials, setIsSavingCredentials] =
    useState<boolean>(false);
  const [credModalError, setCredModalError] = useState<string | null>(null);

  // 3. Modal: Vincular / Configurar Cuenta de Meta para un Restaurante
  const [metaTargetClient, setMetaTargetClient] =
    useState<ClientTenantSummaryDTO | null>(null);
  const [linkUseMasterToken, setLinkUseMasterToken] = useState<boolean>(true);
  const [linkChannelType, setLinkChannelType] =
    useState<ChannelType>("INSTAGRAM");
  const [linkDisplayIdentifier, setLinkDisplayIdentifier] =
    useState<string>("@");
  const [linkExternalAccountId, setLinkExternalAccountId] =
    useState<string>("");
  const [linkPhoneNumberId, setLinkPhoneNumberId] = useState<string>("");
  const [linkAccessToken, setLinkAccessToken] = useState<string>("");
  const [linkVerifyToken, setLinkVerifyToken] = useState<string>("");
  const [isSavingMeta, setIsSavingMeta] = useState<boolean>(false);
  const [metaModalError, setMetaModalError] = useState<string | null>(null);

  // Auto-Discovery via Meta Graph API Token Inspector (Master or Custom)
  const [isInspectingToken, setIsInspectingToken] = useState<boolean>(false);
  const [discoveredAssets, setDiscoveredAssets] = useState<
    DiscoveredMetaAssetDTO[]
  >([]);
  const [inspectFeedbackMsg, setInspectFeedbackMsg] = useState<string | null>(
    null
  );
  const [isRefreshingTokens, setIsRefreshingTokens] = useState<boolean>(false);
  const [refreshTokensMsg, setRefreshTokensMsg] = useState<string | null>(null);

  // Deactivate / Delete Client Confirmation Modal
  const [deleteTargetClient, setDeleteTargetClient] =
    useState<ClientTenantSummaryDTO | null>(null);
  const [isDeletingClient, setIsDeletingClient] = useState<boolean>(false);
  const [togglingActiveTenantId, setTogglingActiveTenantId] = useState<
    string | null
  >(null);

  const fetchClients = useCallback(async () => {
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const list = await playmaticApi.clients.list();
      setClients(list);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMsg(err.message);
      } else {
        setErrorMsg(
          "No se pudo cargar el listado de clientes de la plataforma."
        );
      }
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchClients();
  }, [fetchClients]);

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (
        event.data &&
        typeof event.data === "object" &&
        event.data.type === "PLAYMATIC_META_OAUTH_SUCCESS"
      ) {
        setRefreshTokensMsg(
          "¡Cuenta de Instagram conectada y activada automáticamente mediante OAuth 1-Clic!"
        );
        setMetaTargetClient(null);
        void fetchClients();
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [fetchClients]);

  const handleLaunchOAuthPopup = async (
    tenantId: string,
    provider: "instagram" | "facebook" = "instagram"
  ) => {
    setErrorMsg(null);
    try {
      const redirectUri = `${window.location.origin}/oauth/meta/callback`;
      const res = await playmaticApi.clients.getMetaOAuthUrl({
        redirect_uri: redirectUri,
        tenant_id: tenantId,
        provider,
      });
      window.open(
        res.authorization_url,
        "PlaymaticMetaOAuth",
        "width=620,height=740,menubar=no,toolbar=no,location=no,status=no"
      );
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMsg(err.message);
      } else {
        setErrorMsg("No se pudo iniciar la ventana OAuth de Instagram.");
      }
    }
  };

  const handleCopyOAuthLink = async (
    tenantId: string,
    restaurantName: string,
    provider: "instagram" | "facebook" = "instagram"
  ) => {
    setErrorMsg(null);
    try {
      const redirectUri = `${window.location.origin}/oauth/meta/callback`;
      const res = await playmaticApi.clients.getMetaOAuthUrl({
        redirect_uri: redirectUri,
        tenant_id: tenantId,
        provider,
      });
      await navigator.clipboard.writeText(res.authorization_url);
      setRefreshTokensMsg(
        `Enlace de inicio de sesión directo con Instagram copiado para ${restaurantName}. Envíalo al cliente para que inicie sesión sin necesitar Facebook.`
      );
      setTimeout(() => setRefreshTokensMsg(null), 6000);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMsg(err.message);
      } else {
        setErrorMsg("No se pudo generar el enlace OAuth.");
      }
    }
  };

  const handleCopyCredentialsText = async (
    restaurantName: string,
    email: string,
    password: string
  ) => {
    const loginUrl =
      typeof window !== "undefined"
        ? `${window.location.origin}/login`
        : "http://localhost:3000/login";
    const text = [
      `Credenciales de acceso a Playmatic — ${restaurantName}`,
      `Panel de gestión: ${loginUrl}`,
      `Usuario (Email): ${email}`,
      `Contraseña: ${password}`,
    ].join("\n");
    try {
      await navigator.clipboard.writeText(text);
      setCopiedBanner(true);
      setTimeout(() => setCopiedBanner(false), 3000);
    } catch {
      // Fallback ignored
    }
  };

  const handleCreateClientSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreateModalError(null);
    setIsSubmittingCreate(true);

    try {
      const effectiveToken =
        bindMetaNow && !createUseMasterToken && metaAccessToken.trim()
          ? metaAccessToken.trim()
          : null;

      const created = await playmaticApi.clients.create({
        restaurant_name: newRestName.trim(),
        contact_email: ownerEmail.trim(),
        contact_phone: newRestPhone.trim() || null,
        max_concurrent_party_size: Number(newRestMaxPax) || 60,
        seed_default_schedule_and_tables: seedDefaults,
        owner_full_name: ownerFullName.trim(),
        owner_email: ownerEmail.trim(),
        owner_password: ownerPassword,
        meta_channel_type: bindMetaNow ? metaChannelType : null,
        meta_display_identifier: bindMetaNow ? metaDisplayHandle.trim() : null,
        meta_external_account_id: bindMetaNow
          ? metaExternalAccountId.trim()
          : null,
        meta_phone_number_id:
          bindMetaNow && metaPhoneNumberId.trim()
            ? metaPhoneNumberId.trim()
            : null,
        meta_access_token: effectiveToken,
      });

      setClients((prev) => [...prev, created]);
      setIssuedCredentialsBanner({
        restaurantName: created.name,
        email: ownerEmail.trim().toLowerCase(),
        password: ownerPassword,
      });
      setIsCreateModalOpen(false);
      setNewRestName("");
      setOwnerFullName("");
      setOwnerEmail("");
      setOwnerPassword(generateRandomPassword());
      setBindMetaNow(false);
      setCreateUseMasterToken(true);
      setMetaExternalAccountId("");
      setMetaAccessToken("");
    } catch (err) {
      if (err instanceof ApiClientError) {
        setCreateModalError(err.message);
      } else {
        setCreateModalError("Error al dar de alta el nuevo restaurante.");
      }
    } finally {
      setIsSubmittingCreate(false);
    }
  };

  const openCredentialsModal = (
    client: ClientTenantSummaryDTO,
    existingUser?: ClientUserItemDTO
  ) => {
    setCredentialsTargetClient(client);
    setCredModalError(null);
    const targetUser = existingUser || client.users[0];
    if (targetUser) {
      setSelectedExistingUserId(targetUser.id);
      setCredFullName(targetUser.full_name);
      setCredEmail(targetUser.email);
    } else {
      setSelectedExistingUserId("");
      setCredFullName(`Dirección ${client.name}`);
      setCredEmail(client.contact_email || `admin@${client.slug}.es`);
    }
    setCredPassword(generateRandomPassword());
  };

  const handleSaveUserCredentials = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!credentialsTargetClient) return;
    setCredModalError(null);
    setIsSavingCredentials(true);

    try {
      await playmaticApi.clients.upsertUserCredentials(
        credentialsTargetClient.id,
        {
          user_id: selectedExistingUserId || null,
          full_name: credFullName.trim(),
          email: credEmail.trim(),
          password: credPassword,
          role: "OWNER",
          is_active: true,
        }
      );

      setIssuedCredentialsBanner({
        restaurantName: credentialsTargetClient.name,
        email: credEmail.trim().toLowerCase(),
        password: credPassword,
      });
      setCredentialsTargetClient(null);
      await fetchClients();
    } catch (err) {
      if (err instanceof ApiClientError) {
        setCredModalError(err.message);
      } else {
        setCredModalError(
          "No se pudieron guardar las credenciales del usuario."
        );
      }
    } finally {
      setIsSavingCredentials(false);
    }
  };

  const openMetaLinkModal = (client: ClientTenantSummaryDTO) => {
    setMetaTargetClient(client);
    setMetaModalError(null);
    setDiscoveredAssets([]);
    setInspectFeedbackMsg(null);
    setLinkUseMasterToken(true);
    const existingIg = client.channels.find(
      (c) => c.channel_type === "INSTAGRAM"
    );
    if (existingIg) {
      setLinkChannelType("INSTAGRAM");
      setLinkDisplayIdentifier(
        existingIg.display_identifier || `@${client.slug}`
      );
      setLinkExternalAccountId(existingIg.external_account_id);
      setLinkPhoneNumberId(existingIg.phone_number_id || "");
      setLinkVerifyToken(existingIg.verify_token || "");
    } else {
      setLinkChannelType("INSTAGRAM");
      setLinkDisplayIdentifier(`@${client.slug.replace(/-/g, "")}`);
      setLinkExternalAccountId("");
      setLinkPhoneNumberId("");
      setLinkVerifyToken("");
    }
    setLinkAccessToken("");
  };

  const handleInspectToken = async (
    rawToken: string | null | undefined,
    mode: "CREATE" | "LINK"
  ) => {
    setIsInspectingToken(true);
    setInspectFeedbackMsg(null);
    try {
      const cleanToken = rawToken ? rawToken.trim() : null;
      const res = await playmaticApi.clients.inspectMetaToken(cleanToken);
      setDiscoveredAssets(res.assets);
      setInspectFeedbackMsg(res.message);
      const firstAsset = res.assets[0];
      if (res.assets.length === 1 && firstAsset) {
        if (mode === "LINK") {
          setLinkExternalAccountId(firstAsset.page_id);
          setLinkPhoneNumberId(
            firstAsset.instagram_business_account_id || ""
          );
          setLinkDisplayIdentifier(
            firstAsset.instagram_username || firstAsset.page_name
          );
          if (!linkUseMasterToken) {
            setLinkAccessToken(firstAsset.page_access_token);
          }
        } else {
          setMetaExternalAccountId(firstAsset.page_id);
          setMetaPhoneNumberId(
            firstAsset.instagram_business_account_id || ""
          );
          setMetaDisplayHandle(
            firstAsset.instagram_username || firstAsset.page_name
          );
          if (!createUseMasterToken) {
            setMetaAccessToken(firstAsset.page_access_token);
          }
        }
      }
    } catch (err) {
      if (err instanceof ApiClientError) {
        setInspectFeedbackMsg(err.message);
      } else {
        setInspectFeedbackMsg("No se pudo verificar el token contra Meta.");
      }
    } finally {
      setIsInspectingToken(false);
    }
  };

  const handleRefreshAllTokens = async () => {
    setIsRefreshingTokens(true);
    setRefreshTokensMsg(null);
    setErrorMsg(null);
    try {
      const res = await playmaticApi.clients.refreshMetaTokens();
      setRefreshTokensMsg(res.message);
      await fetchClients();
      setTimeout(() => setRefreshTokensMsg(null), 6000);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMsg(err.message);
      } else {
        setErrorMsg("No se pudieron sincronizar los tokens de Meta.");
      }
    } finally {
      setIsRefreshingTokens(false);
    }
  };

  const handleSaveMetaChannel = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!metaTargetClient) return;
    setMetaModalError(null);
    setIsSavingMeta(true);

    try {
      await playmaticApi.clients.upsertClientChannel(metaTargetClient.id, {
        channel_type: linkChannelType,
        display_identifier: linkDisplayIdentifier.trim(),
        external_account_id: linkExternalAccountId.trim(),
        phone_number_id: linkPhoneNumberId.trim() || null,
        access_token: linkUseMasterToken ? null : linkAccessToken.trim() || null,
        verify_token: linkVerifyToken.trim() || null,
        is_active: true,
      });
      setMetaTargetClient(null);
      await fetchClients();
    } catch (err) {
      if (err instanceof ApiClientError) {
        setMetaModalError(err.message);
      } else {
        setMetaModalError("No se pudo vincular la cuenta de Meta.");
      }
    } finally {
      setIsSavingMeta(false);
    }
  };

  const handleDeleteChannel = async (tenantId: string, channelId: string) => {
    try {
      await playmaticApi.clients.deleteClientChannel(tenantId, channelId);
      await fetchClients();
    } catch {
      setErrorMsg("No se pudo desvincular el canal seleccionado.");
    }
  };

  const handleSwitchToRestaurant = async (client: ClientTenantSummaryDTO) => {
    setSwitchingTenantId(client.id);
    setErrorMsg(null);
    try {
      await playmaticApi.clients.switchToClient(client.id);
      await refreshTenant();
      router.push("/dashboard/reservations");
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMsg(err.message);
      } else {
        setErrorMsg("No se pudo cambiar al panel del restaurante.");
      }
    } finally {
      setSwitchingTenantId(null);
    }
  };

  const handleToggleClientActive = async (client: ClientTenantSummaryDTO) => {
    setTogglingActiveTenantId(client.id);
    setErrorMsg(null);
    try {
      const updated = await playmaticApi.clients.update(client.id, {
        is_active: !client.is_active,
        bot_globally_enabled: !client.is_active,
      });
      setClients((prev) =>
        prev.map((c) => (c.id === client.id ? updated : c))
      );
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMsg(err.message);
      } else {
        setErrorMsg("No se pudo actualizar el estado del restaurante.");
      }
    } finally {
      setTogglingActiveTenantId(null);
    }
  };

  const handleConfirmDeleteClient = async () => {
    if (!deleteTargetClient) return;
    setIsDeletingClient(true);
    setErrorMsg(null);
    try {
      await playmaticApi.clients.remove(deleteTargetClient.id);
      setClients((prev) => prev.filter((c) => c.id !== deleteTargetClient.id));
      setDeleteTargetClient(null);
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMsg(err.message);
      } else {
        setErrorMsg("No se pudo dar de baja definitiva al restaurante.");
      }
    } finally {
      setIsDeletingClient(false);
    }
  };

  const totalMetaChannels = clients.reduce(
    (acc, c) => acc + c.channels.length,
    0
  );
  const totalUsers = clients.reduce((acc, c) => acc + c.users.length, 0);
  const totalBookingsAcrossClients = clients.reduce(
    (acc, c) => acc + c.reservations_count,
    0
  );

  return (
    <div className="mx-auto max-w-[1600px] space-y-6 pb-8">
      {/* Header Bar */}
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="font-display text-lg font-extrabold uppercase tracking-wider text-white sm:text-2xl">
              Gestión de Clientes (Restaurantes)
            </h1>
            <Badge variant="info" dot>
              Panel Super-Admin Playmatic
            </Badge>
          </div>
          <p className="mt-1 text-sm text-zinc-400">
            Da de alta nuevos restaurantes en Playmatic, asigna su usuario y
            contraseña de acceso y vincula sus cuentas de Meta (Instagram Direct
            y WhatsApp).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <Button
            variant="outline"
            size="md"
            isLoading={isRefreshingTokens}
            onClick={handleRefreshAllTokens}
            leftIcon={<ShieldCheck className="h-4 w-4 text-emerald-400" />}
          >
            Sincronizar / Renovar Tokens
          </Button>
          <Button
            variant="outline"
            size="md"
            onClick={fetchClients}
            leftIcon={<RefreshCw className="h-4 w-4 text-[#00f2fe]" />}
          >
            Actualizar
          </Button>
          <Button
            variant="primary"
            size="md"
            onClick={() => {
              setCreateModalError(null);
              setOwnerPassword(generateRandomPassword());
              setCreateUseMasterToken(true);
              setIsCreateModalOpen(true);
            }}
            leftIcon={<Plus className="h-4 w-4" />}
          >
            Dar de Alta Nuevo Restaurante
          </Button>
        </div>
      </div>

      {refreshTokensMsg && (
        <div className="flex items-center gap-2.5 rounded-2xl border border-[#00f2fe]/40 bg-[#00f2fe]/10 px-4 py-3 text-xs font-semibold text-[#00f2fe]">
          <ShieldCheck className="h-4 w-4 shrink-0" />
          <span>{refreshTokensMsg}</span>
        </div>
      )}

      {/* Recently Created / Updated Credentials Banner (Ready to Copy & Send to Client) */}
      {issuedCredentialsBanner && (
        <div className="rounded-2xl border border-emerald-500/40 bg-emerald-500/10 p-4 backdrop-blur-xl">
          <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
            <div className="space-y-1">
              <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-emerald-300">
                <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                <span>
                  Credenciales de Acceso Listas para{" "}
                  {issuedCredentialsBanner.restaurantName}
                </span>
              </div>
              <p className="text-xs text-zinc-300">
                Envía estos datos al dueño del restaurante para que pueda
                iniciar sesión en{" "}
                <code className="rounded bg-black/40 px-1.5 py-0.5 font-mono text-[#00f2fe]">
                  /login
                </code>{" "}
                y gestionar su local y sus canales de Meta:
              </p>
              <div className="mt-2 flex flex-wrap items-center gap-4 pt-1 font-mono text-xs">
                <span className="rounded-lg border border-white/10 bg-[#121316] px-3 py-1.5 text-white">
                  Usuario:{" "}
                  <strong className="text-[#00f2fe]">
                    {issuedCredentialsBanner.email}
                  </strong>
                </span>
                <span className="rounded-lg border border-white/10 bg-[#121316] px-3 py-1.5 text-white">
                  Contraseña:{" "}
                  <strong className="text-emerald-300">
                    {issuedCredentialsBanner.password}
                  </strong>
                </span>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <Button
                variant="primary"
                size="sm"
                onClick={() =>
                  handleCopyCredentialsText(
                    issuedCredentialsBanner.restaurantName,
                    issuedCredentialsBanner.email,
                    issuedCredentialsBanner.password
                  )
                }
                leftIcon={
                  copiedBanner ? (
                    <Check className="h-4 w-4" />
                  ) : (
                    <Copy className="h-4 w-4" />
                  )
                }
              >
                {copiedBanner ? "¡Copiado!" : "Copiar Credenciales"}
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={() => setIssuedCredentialsBanner(null)}
              >
                Cerrar
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Top Overview Scorecards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="playmatic-glass rounded-2xl p-4">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
              Restaurantes Clientes
            </span>
            <Store className="h-4 w-4 text-[#00f2fe]" />
          </div>
          <p className="mt-2 font-display text-2xl font-extrabold text-white">
            {clients.length}
          </p>
          <p className="mt-0.5 text-xs text-zinc-500">
            {clients.filter((c) => c.is_active).length} activos en plataforma
          </p>
        </div>

        <div className="playmatic-glass rounded-2xl p-4">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
              Cuentas Meta Conectadas
            </span>
            <Instagram className="h-4 w-4 text-pink-400" />
          </div>
          <p className="mt-2 font-display text-2xl font-extrabold text-[#00f2fe]">
            {totalMetaChannels}
          </p>
          <p className="mt-0.5 text-xs text-zinc-500">
            Instagram Direct &amp; WhatsApp Cloud API
          </p>
        </div>

        <div className="playmatic-glass rounded-2xl p-4">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
              Accesos de Clientes
            </span>
            <KeyRound className="h-4 w-4 text-emerald-400" />
          </div>
          <p className="mt-2 font-display text-2xl font-extrabold text-emerald-400">
            {totalUsers}
          </p>
          <p className="mt-0.5 text-xs text-zinc-500">
            Usuarios administradores habilitados
          </p>
        </div>

        <div className="playmatic-glass rounded-2xl p-4">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
              Reservas Totales Red
            </span>
            <Users className="h-4 w-4 text-purple-400" />
          </div>
          <p className="mt-2 font-display text-2xl font-extrabold text-white">
            {totalBookingsAcrossClients}
          </p>
          <p className="mt-0.5 text-xs text-zinc-500">
            Gestionadas en todos los locales
          </p>
        </div>
      </div>

      {errorMsg && (
        <div className="rounded-2xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-xs font-medium text-rose-300">
          {errorMsg}
        </div>
      )}

      {/* Client Restaurants Grid */}
      {isLoading ? (
        <div className="flex flex-col items-center justify-center py-16">
          <Loader2 className="h-7 w-7 animate-spin text-[#00f2fe]" />
          <p className="mt-2 text-xs text-zinc-400">
            Cargando cartera de restaurantes clientes...
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
          {clients.map((client) => {
            const isCurrentActive = activeTenant?.id === client.id;
            return (
              <div
                key={client.id}
                className={`playmatic-glass flex flex-col justify-between rounded-2xl p-5 transition-all ${
                  isCurrentActive
                    ? "ring-1 ring-[#00f2fe]/50 bg-[#00f2fe]/[0.03]"
                    : ""
                }`}
              >
                <div>
                  {/* Card Top Header */}
                  <div className="flex flex-wrap items-start justify-between gap-3 border-b border-white/8 pb-4">
                    <div className="flex items-start gap-3">
                      <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-[#00f2fe]/30 bg-[#00f2fe]/10 font-display text-sm font-bold text-[#00f2fe]">
                        {client.name.slice(0, 2).toUpperCase()}
                      </div>
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <h2 className="text-base font-bold text-white">
                            {client.name}
                          </h2>
                          {isCurrentActive && (
                            <span className="rounded-full border border-[#00f2fe]/40 bg-[#00f2fe]/15 px-2 py-0.5 text-[10px] font-semibold text-[#00f2fe]">
                              Panel Activo Ahora
                            </span>
                          )}
                          <Badge
                            variant={client.is_active ? "success" : "default"}
                            dot
                          >
                            {client.is_active ? "Activo" : "Inactivo"}
                          </Badge>
                        </div>
                        <p className="mt-0.5 font-mono text-[11px] text-zinc-400">
                          slug: {client.slug} · Aforo:{" "}
                          {client.max_concurrent_party_size} PAX ·{" "}
                          {client.tables_count} mesas ·{" "}
                          {client.reservations_count} reservas
                        </p>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        variant={isCurrentActive ? "outline" : "primary"}
                        size="sm"
                        isLoading={switchingTenantId === client.id}
                        onClick={() => handleSwitchToRestaurant(client)}
                        leftIcon={<ArrowRightCircle className="h-3.5 w-3.5" />}
                      >
                        {isCurrentActive
                          ? "Viendo este Local"
                          : "Entrar a su Panel"}
                      </Button>

                      <button
                        type="button"
                        onClick={() => handleToggleClientActive(client)}
                        disabled={togglingActiveTenantId === client.id}
                        className={`inline-flex items-center gap-1 rounded-xl border px-2.5 py-1.5 text-xs font-semibold transition-colors ${
                          client.is_active
                            ? "border-amber-500/35 bg-amber-500/10 text-amber-300 hover:bg-amber-500/20"
                            : "border-emerald-500/35 bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/20"
                        }`}
                        title={
                          client.is_active
                            ? "Suspender servicio temporalmente"
                            : "Reactivar restaurante"
                        }
                      >
                        <Power className="h-3.5 w-3.5" />
                        <span>
                          {client.is_active ? "Suspender" : "Reactivar"}
                        </span>
                      </button>

                      {!isCurrentActive && (
                        <button
                          type="button"
                          onClick={() => setDeleteTargetClient(client)}
                          className="inline-flex items-center gap-1 rounded-xl border border-rose-500/35 bg-rose-500/10 px-2.5 py-1.5 text-xs font-semibold text-rose-300 transition-colors hover:bg-rose-500/20"
                          title="Dar de baja definitiva y eliminar restaurante"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                          <span>Dar de Baja</span>
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Section A: Access Credentials (Users) */}
                  <div className="mt-4 rounded-xl border border-white/8 bg-[#121316]/80 p-3.5">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2 text-xs font-semibold text-white">
                        <KeyRound className="h-3.5 w-3.5 text-[#00f2fe]" />
                        <span>Credenciales de Acceso del Cliente</span>
                      </div>
                      <button
                        type="button"
                        onClick={() => openCredentialsModal(client)}
                        className="inline-flex items-center gap-1 rounded-lg border border-[#00f2fe]/30 bg-[#00f2fe]/10 px-2.5 py-1 text-[11px] font-semibold text-[#00f2fe] transition-colors hover:bg-[#00f2fe]/20"
                      >
                        <UserPlus className="h-3 w-3" />
                        <span>
                          {client.users.length > 0
                            ? "Cambiar Contraseña / Añadir Usuario"
                            : "Crear Usuario y Contraseña"}
                        </span>
                      </button>
                    </div>

                    {client.users.length === 0 ? (
                      <p className="mt-2 text-xs text-amber-300">
                        Sin usuario asignado. Pulsa «Crear Usuario y Contraseña»
                        para darle acceso.
                      </p>
                    ) : (
                      <div className="mt-2.5 space-y-1.5">
                        {client.users.map((u) => (
                          <div
                            key={u.id}
                            className="flex items-center justify-between rounded-lg border border-white/6 bg-white/[0.02] px-3 py-1.5 text-xs"
                          >
                            <div className="flex items-center gap-2 min-w-0">
                              <UserCheck className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
                              <span className="font-medium text-white truncate">
                                {u.full_name}
                              </span>
                              <span className="font-mono text-zinc-400 truncate">
                                ({u.email})
                              </span>
                            </div>
                            <button
                              type="button"
                              onClick={() => openCredentialsModal(client, u)}
                              className="shrink-0 text-[11px] font-medium text-[#00f2fe] hover:underline"
                            >
                              Restablecer clave
                            </button>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Section B: Connected Meta Accounts (Instagram / WhatsApp) */}
                  <div className="mt-3.5 rounded-xl border border-white/8 bg-[#121316]/80 p-3.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2 text-xs font-semibold text-white">
                        <Link2 className="h-3.5 w-3.5 text-pink-400" />
                        <span>Vinculación con Meta (Instagram / WhatsApp)</span>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => handleLaunchOAuthPopup(client.id)}
                          className="inline-flex items-center gap-1 rounded-lg border border-pink-500/45 bg-gradient-to-r from-pink-500/20 to-purple-500/20 px-2.5 py-1 text-[11px] font-semibold text-pink-200 transition-colors hover:from-pink-500/30 hover:to-purple-500/30"
                          title="Abrir ventana oficial de inicio de sesión de Meta/Instagram (1 Clic)"
                        >
                          <ExternalLink className="h-3 w-3 text-pink-400" />
                          <span>Conectar IG (1 Clic)</span>
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            handleCopyOAuthLink(client.id, client.name)
                          }
                          className="inline-flex items-center gap-1 rounded-lg border border-white/15 bg-white/5 px-2 py-1 text-[11px] font-medium text-zinc-300 transition-colors hover:bg-white/10"
                          title="Copiar enlace de autorización para enviárselo al dueño del restaurante"
                        >
                          <Copy className="h-3 w-3 text-[#00f2fe]" />
                          <span>Copiar Link OAuth</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => openMetaLinkModal(client)}
                          className="inline-flex items-center gap-1 rounded-lg border border-[#00f2fe]/35 bg-[#00f2fe]/10 px-2.5 py-1 text-[11px] font-semibold text-[#00f2fe] transition-colors hover:bg-[#00f2fe]/20"
                        >
                          <Instagram className="h-3 w-3" />
                          <span>Configurar / Autodetectar</span>
                        </button>
                      </div>
                    </div>

                    {client.channels.length === 0 ? (
                      <div className="mt-2 flex items-center justify-between rounded-lg border border-dashed border-amber-500/30 bg-amber-500/5 px-3 py-2 text-xs text-amber-200">
                        <span>
                          Sin cuenta de Meta vinculada todavía. Conéctala desde aquí («Vincular Cuenta Meta») antes de entregarle las credenciales al cliente.
                        </span>
                      </div>
                    ) : (
                      <div className="mt-2.5 space-y-2">
                        {client.channels.map((ch) => {
                          const isIG = ch.channel_type === "INSTAGRAM";
                          return (
                            <div
                              key={ch.id}
                              className="flex items-center justify-between gap-2 rounded-lg border border-white/8 bg-white/[0.02] px-3 py-2 text-xs"
                            >
                              <div className="flex items-center gap-2.5 min-w-0">
                                {isIG ? (
                                  <Instagram className="h-4 w-4 shrink-0 text-pink-400" />
                                ) : (
                                  <MessageCircle className="h-4 w-4 shrink-0 text-emerald-400" />
                                )}
                                <div className="min-w-0">
                                  <div className="flex flex-wrap items-center gap-2">
                                    <span className="font-semibold text-white">
                                      {ch.display_identifier || ch.channel_type}
                                    </span>
                                    <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-medium text-emerald-300">
                                      Conectado
                                    </span>
                                    {ch.uses_master_token ? (
                                      <span className="rounded border border-[#00f2fe]/35 bg-[#00f2fe]/10 px-1.5 py-0.5 text-[10px] font-semibold text-[#00f2fe]">
                                        Token Maestro Playmatic
                                      </span>
                                    ) : (
                                      <span className="rounded border border-purple-500/35 bg-purple-500/10 px-1.5 py-0.5 text-[10px] font-semibold text-purple-300">
                                        Token Auto-Renovable
                                      </span>
                                    )}
                                  </div>
                                  <p className="truncate font-mono text-[10px] text-zinc-400">
                                    ID Meta: {ch.external_account_id} · Credencial:{" "}
                                    {ch.masked_access_token}
                                  </p>
                                </div>
                              </div>

                              <button
                                type="button"
                                onClick={() =>
                                  handleDeleteChannel(client.id, ch.id)
                                }
                                className="rounded p-1 text-zinc-500 hover:bg-rose-500/15 hover:text-rose-400"
                                title="Desvincular canal"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* MODAL 1: Dar de Alta Nuevo Cliente (Restaurante + Usuario/Contraseña + Meta) */}
      <Modal
        isOpen={isCreateModalOpen}
        onClose={() => setIsCreateModalOpen(false)}
        title="Dar de Alta Nuevo Cliente (Restaurante)"
        description="Crea el entorno aislado del restaurante, genera el usuario y contraseña para el dueño y vincula opcionalmente su cuenta de Meta."
        maxWidthClass="max-w-2xl"
      >
        <form onSubmit={handleCreateClientSubmit} className="space-y-5">
          {createModalError && (
            <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs font-medium text-rose-300">
              {createModalError}
            </div>
          )}

          {/* Bloque 1: Datos del Restaurante */}
          <div className="space-y-3 rounded-xl border border-white/10 bg-[#121316] p-4">
            <h3 className="text-xs font-bold uppercase tracking-wider text-[#00f2fe]">
              1. Datos del Restaurante
            </h3>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="sm:col-span-2">
                <Input
                  label="Nombre Comercial del Restaurante"
                  required
                  placeholder="Ej. Restaurante El Pimpi Málaga"
                  value={newRestName}
                  onChange={(e) => setNewRestName(e.target.value)}
                />
              </div>
              <Input
                label="Aforo Máx. Simultáneo (PAX)"
                type="number"
                min={10}
                max={500}
                required
                value={newRestMaxPax}
                onChange={(e) => setNewRestMaxPax(Number(e.target.value))}
              />
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Input
                label="Teléfono del Restaurante"
                placeholder="+34 952 00 00 00"
                value={newRestPhone}
                onChange={(e) => setNewRestPhone(e.target.value)}
              />
              <div className="flex items-end pb-1">
                <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-zinc-300">
                  <input
                    type="checkbox"
                    checked={seedDefaults}
                    onChange={(e) => setSeedDefaults(e.target.checked)}
                    className="rounded border-white/20 bg-[#121316] text-[#00f2fe]"
                  />
                  <span>
                    Crear turnos base (Comida/Cena) y plano de mesas inicial
                  </span>
                </label>
              </div>
            </div>
          </div>

          {/* Bloque 2: Credenciales de Acceso para el Cliente */}
          <div className="space-y-3 rounded-xl border border-white/10 bg-[#121316] p-4">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-bold uppercase tracking-wider text-emerald-400">
                2. Usuario y Contraseña de Acceso al Panel
              </h3>
              <button
                type="button"
                onClick={() => setOwnerPassword(generateRandomPassword())}
                className="text-[11px] font-semibold text-[#00f2fe] hover:underline"
              >
                Generar otra contraseña
              </button>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <Input
                label="Nombre del Responsable"
                required
                placeholder="Ej. Laura Gómez"
                value={ownerFullName}
                onChange={(e) => setOwnerFullName(e.target.value)}
              />
              <Input
                label="Email de Acceso (Usuario)"
                type="email"
                required
                placeholder="laura@restaurante.es"
                value={ownerEmail}
                onChange={(e) => setOwnerEmail(e.target.value)}
              />
              <Input
                label="Contraseña Asignada"
                type="text"
                required
                value={ownerPassword}
                onChange={(e) => setOwnerPassword(e.target.value)}
              />
            </div>
          </div>

          {/* Bloque 3: Vinculación de Meta Gestionada por Nosotros */}
          <div className="space-y-3 rounded-xl border border-white/10 bg-[#121316] p-4">
            <label className="flex cursor-pointer items-center justify-between">
              <div>
                <h3 className="text-xs font-bold uppercase tracking-wider text-pink-400">
                  3. Dejar Conectada la Cuenta de Meta del Local (Gestionado por Playmatic)
                </h3>
                <p className="text-[11px] text-zinc-400">
                  Conecta el token de Meta ahora o hazlo antes de entregarle las credenciales al cliente para que reciba el panel 100% operativo.
                </p>
              </div>
              <input
                type="checkbox"
                checked={bindMetaNow}
                onChange={(e) => setBindMetaNow(e.target.checked)}
                className="h-4 w-4 rounded border-white/20 bg-[#121316] text-[#00f2fe]"
              />
            </label>

            {bindMetaNow && (
              <div className="mt-3 space-y-3 border-t border-white/10 pt-3">
                {/* Selector Modo Token: Master Automático vs Token Individual */}
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#00f2fe]/30 bg-[#00f2fe]/5 px-3.5 py-2.5">
                  <div>
                    <p className="text-xs font-bold text-[#00f2fe]">
                      {createUseMasterToken
                        ? "Modo Token Maestro Playmatic (Sin generar ni pegar tokens en Meta)"
                        : "Modo Token Individual (Auto-canje a permanente + renovación)"}
                    </p>
                    <p className="text-[11px] text-zinc-300">
                      {createUseMasterToken
                        ? "Playmatic emite su propia credencial interna (pm_tok_...) y opera usando el System User Token maestro del servidor."
                        : "Si pegas un token temporal, Playmatic lo convertirá automáticamente a larga duración y lo renovará."}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      isLoading={isInspectingToken}
                      onClick={() =>
                        handleInspectToken(
                          createUseMasterToken ? null : metaAccessToken,
                          "CREATE"
                        )
                      }
                      leftIcon={<Sparkles className="h-3.5 w-3.5 text-[#00f2fe]" />}
                    >
                      {createUseMasterToken
                        ? "Autodetectar desde Cuenta Maestra"
                        : "Autodetectar IDs"}
                    </Button>
                    <button
                      type="button"
                      onClick={() =>
                        setCreateUseMasterToken((prev) => !prev)
                      }
                      className="text-[11px] font-semibold text-zinc-400 underline hover:text-white"
                    >
                      {createUseMasterToken
                        ? "Usar token individual"
                        : "Usar Token Maestro Playmatic"}
                    </button>
                  </div>
                </div>

                {!createUseMasterToken && (
                  <Input
                    label="Meta Access Token Individual (Se canjeará a permanente automáticamente)"
                    placeholder="IGAA... o EAAB..."
                    value={metaAccessToken}
                    onChange={(e) => setMetaAccessToken(e.target.value)}
                  />
                )}

                {inspectFeedbackMsg && (
                  <p className="text-xs text-[#00f2fe]">{inspectFeedbackMsg}</p>
                )}

                {discoveredAssets.length > 1 && (
                  <div className="space-y-1.5">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-zinc-300">
                      Selecciona la cuenta detectada:
                    </p>
                    {discoveredAssets.map((asset) => (
                      <button
                        key={asset.page_id}
                        type="button"
                        onClick={() => {
                          setMetaExternalAccountId(asset.page_id);
                          setMetaPhoneNumberId(
                            asset.instagram_business_account_id || ""
                          );
                          setMetaDisplayHandle(
                            asset.instagram_username || asset.page_name
                          );
                          if (!createUseMasterToken) {
                            setMetaAccessToken(asset.page_access_token);
                          }
                        }}
                        className="flex w-full items-center justify-between rounded-lg border border-white/10 bg-[#16181d] px-3 py-2 text-left text-xs hover:border-[#00f2fe]/50"
                      >
                        <div>
                          <span className="font-bold text-white">
                            {asset.page_name}
                          </span>{" "}
                          {asset.instagram_username && (
                            <span className="text-[#00f2fe]">
                              ({asset.instagram_username})
                            </span>
                          )}
                        </div>
                        <span className="font-mono text-[11px] text-zinc-400">
                          ID: {asset.page_id}
                        </span>
                      </button>
                    ))}
                  </div>
                )}

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <div>
                    <label className="block text-xs font-semibold uppercase tracking-wider text-zinc-300">
                      Canal de Meta
                    </label>
                    <select
                      value={metaChannelType}
                      onChange={(e) =>
                        setMetaChannelType(e.target.value as ChannelType)
                      }
                      className="mt-1.5 block w-full rounded-xl border border-white/10 bg-[#16181d] px-3 py-2 text-sm text-white focus:border-[#00f2fe] focus:outline-none"
                    >
                      <option value="INSTAGRAM">Instagram Direct</option>
                      <option value="WHATSAPP">WhatsApp Cloud API</option>
                    </select>
                  </div>

                  <Input
                    label="@Usuario o Teléfono visible"
                    placeholder="@elpimpimalaga"
                    value={metaDisplayHandle}
                    onChange={(e) => setMetaDisplayHandle(e.target.value)}
                  />

                  <Input
                    label="Meta Page ID / IG Business ID"
                    required={bindMetaNow}
                    placeholder="Ej. 1398996086634668"
                    value={metaExternalAccountId}
                    onChange={(e) => setMetaExternalAccountId(e.target.value)}
                  />
                </div>
              </div>
            )}
          </div>

          <div className="flex items-center justify-end gap-2.5 border-t border-white/10 pt-4">
            <Button
              type="button"
              variant="outline"
              onClick={() => setIsCreateModalOpen(false)}
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              variant="primary"
              isLoading={isSubmittingCreate}
            >
              Crear Cliente y Generar Acceso
            </Button>
          </div>
        </form>
      </Modal>

      {/* MODAL 2: Gestionar Usuario y Contraseña de un Cliente */}
      <Modal
        isOpen={Boolean(credentialsTargetClient)}
        onClose={() => setCredentialsTargetClient(null)}
        title={
          credentialsTargetClient
            ? `Credenciales de Acceso — ${credentialsTargetClient.name}`
            : "Credenciales de Acceso"
        }
        description="Asigna un nuevo usuario o restablece la contraseña para que el cliente entre a su panel."
      >
        <form onSubmit={handleSaveUserCredentials} className="space-y-4">
          {credModalError && (
            <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs font-medium text-rose-300">
              {credModalError}
            </div>
          )}

          {credentialsTargetClient &&
            credentialsTargetClient.users.length > 0 && (
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-zinc-300">
                  Seleccionar usuario existente o crear uno nuevo
                </label>
                <select
                  value={selectedExistingUserId}
                  onChange={(e) => {
                    const uid = e.target.value;
                    setSelectedExistingUserId(uid);
                    const found = credentialsTargetClient.users.find(
                      (u) => u.id === uid
                    );
                    if (found) {
                      setCredFullName(found.full_name);
                      setCredEmail(found.email);
                    } else {
                      setCredFullName("");
                      setCredEmail("");
                    }
                  }}
                  className="mt-1.5 block w-full rounded-xl border border-white/10 bg-[#121316] px-3 py-2 text-sm text-white focus:border-[#00f2fe] focus:outline-none"
                >
                  {credentialsTargetClient.users.map((u) => (
                    <option key={u.id} value={u.id}>
                      Actualizar: {u.full_name} ({u.email})
                    </option>
                  ))}
                  <option value="">+ Añadir nuevo usuario adicional</option>
                </select>
              </div>
            )}

          <Input
            label="Nombre Completo"
            required
            value={credFullName}
            onChange={(e) => setCredFullName(e.target.value)}
          />

          <Input
            label="Email de Inicio de Sesión (Usuario)"
            type="email"
            required
            value={credEmail}
            onChange={(e) => setCredEmail(e.target.value)}
          />

          <div className="space-y-1">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-wider text-zinc-300">
                Nueva Contraseña
              </span>
              <button
                type="button"
                onClick={() => setCredPassword(generateRandomPassword())}
                className="text-[11px] font-semibold text-[#00f2fe] hover:underline"
              >
                Autogenerar segura
              </button>
            </div>
            <Input
              required
              value={credPassword}
              onChange={(e) => setCredPassword(e.target.value)}
            />
          </div>

          <div className="flex items-center justify-end gap-2.5 border-t border-white/10 pt-4">
            <Button
              type="button"
              variant="outline"
              onClick={() => setCredentialsTargetClient(null)}
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              variant="primary"
              isLoading={isSavingCredentials}
            >
              Guardar Usuario y Contraseña
            </Button>
          </div>
        </form>
      </Modal>

      {/* MODAL 3: Vincular Cuenta de Meta a un Restaurante Cliente */}
      <Modal
        isOpen={Boolean(metaTargetClient)}
        onClose={() => setMetaTargetClient(null)}
        title={
          metaTargetClient
            ? `Vincular Meta — ${metaTargetClient.name}`
            : "Vincular Cuenta de Meta"
        }
        description="Conecta la página de Instagram Direct o el número de WhatsApp Business del restaurante al webhook de Playmatic."
      >
        <form onSubmit={handleSaveMetaChannel} className="space-y-4">
          {metaModalError && (
            <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 text-xs font-medium text-rose-300">
              {metaModalError}
            </div>
          )}

          <div className="space-y-3 rounded-xl border border-[#00f2fe]/25 bg-[#00f2fe]/5 p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="text-xs font-bold text-[#00f2fe]">
                  {linkUseMasterToken
                    ? "1. Credencial Gestionada por Playmatic (Sin pegar token de Meta)"
                    : "1. Token Individual del Local (Auto-canje a permanente + renovación)"}
                </p>
                <p className="text-[11px] text-zinc-300">
                  {linkUseMasterToken
                    ? "No necesitas ir a Meta for Developers a generar un token. Playmatic genera su propia credencial interna (pm_tok_...) y utiliza el System User Token maestro del servidor."
                    : "Pega un token corto o de página y Playmatic lo convertirá automáticamente en token de larga duración renovable."}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  isLoading={isInspectingToken}
                  onClick={() =>
                    handleInspectToken(
                      linkUseMasterToken ? null : linkAccessToken,
                      "LINK"
                    )
                  }
                  leftIcon={<Sparkles className="h-3.5 w-3.5 text-[#00f2fe]" />}
                >
                  {linkUseMasterToken
                    ? "Autodetectar desde Cuenta Maestra"
                    : "Autodetectar Página e IG"}
                </Button>
                <button
                  type="button"
                  onClick={() => setLinkUseMasterToken((prev) => !prev)}
                  className="text-[11px] font-semibold text-zinc-400 underline hover:text-white"
                >
                  {linkUseMasterToken
                    ? "Pegar token individual"
                    : "Usar Token Maestro Playmatic"}
                </button>
              </div>
            </div>

            {!linkUseMasterToken && (
              <Input
                label="Meta Graph API Access Token (Se canjeará a larga duración automáticamente)"
                placeholder="IGAA... o EAAB..."
                value={linkAccessToken}
                onChange={(e) => setLinkAccessToken(e.target.value)}
              />
            )}

            {inspectFeedbackMsg && (
              <p className="text-xs text-[#00f2fe]">{inspectFeedbackMsg}</p>
            )}

            {discoveredAssets.length > 1 && (
              <div className="mt-2 space-y-1.5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-zinc-300">
                  Selecciona la página / cuenta del restaurante:
                </p>
                {discoveredAssets.map((asset) => (
                  <button
                    key={asset.page_id}
                    type="button"
                    onClick={() => {
                      setLinkExternalAccountId(asset.page_id);
                      setLinkPhoneNumberId(
                        asset.instagram_business_account_id || ""
                      );
                      setLinkDisplayIdentifier(
                        asset.instagram_username || asset.page_name
                      );
                      if (!linkUseMasterToken) {
                        setLinkAccessToken(asset.page_access_token);
                      }
                    }}
                    className="flex w-full items-center justify-between rounded-lg border border-white/10 bg-[#121316] px-3 py-2 text-left text-xs hover:border-[#00f2fe]/50"
                  >
                    <div>
                      <span className="font-bold text-white">
                        {asset.page_name}
                      </span>{" "}
                      {asset.instagram_username && (
                        <span className="text-[#00f2fe]">
                          ({asset.instagram_username})
                        </span>
                      )}
                    </div>
                    <span className="font-mono text-[11px] text-zinc-400">
                      Page ID: {asset.page_id}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-zinc-300">
                Plataforma Meta
              </label>
              <select
                value={linkChannelType}
                onChange={(e) =>
                  setLinkChannelType(e.target.value as ChannelType)
                }
                className="mt-1.5 block w-full rounded-xl border border-white/10 bg-[#121316] px-3 py-2.5 text-sm text-white focus:border-[#00f2fe] focus:outline-none"
              >
                <option value="INSTAGRAM">Instagram Direct (Messenger API)</option>
                <option value="WHATSAPP">WhatsApp Business Cloud API</option>
              </select>
            </div>

            <Input
              label="Identificador Visible (@usuario / Tel)"
              required
              placeholder="@restaurante"
              value={linkDisplayIdentifier}
              onChange={(e) => setLinkDisplayIdentifier(e.target.value)}
            />
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Input
              label={
                linkChannelType === "INSTAGRAM"
                  ? "Page ID Principal (entry.id)"
                  : "WhatsApp Business Account ID (WABA)"
              }
              required
              placeholder="Ej. 1398996086634668"
              value={linkExternalAccountId}
              onChange={(e) => setLinkExternalAccountId(e.target.value)}
            />

            <Input
              label={
                linkChannelType === "INSTAGRAM"
                  ? "IG Business Account ID (Secundario)"
                  : "Phone Number ID (WhatsApp)"
              }
              placeholder="Autocompletado o manual"
              value={linkPhoneNumberId}
              onChange={(e) => setLinkPhoneNumberId(e.target.value)}
            />
          </div>

          <Input
            label="Verify Token Personalizado (Opcional)"
            placeholder="Dejar vacío para usar el token maestro de Playmatic"
            value={linkVerifyToken}
            onChange={(e) => setLinkVerifyToken(e.target.value)}
          />

          <div className="flex items-center justify-end gap-2.5 border-t border-white/10 pt-4">
            <Button
              type="button"
              variant="outline"
              onClick={() => setMetaTargetClient(null)}
            >
              Cancelar
            </Button>
            <Button type="submit" variant="primary" isLoading={isSavingMeta}>
              Vincular Cuenta Meta
            </Button>
          </div>
        </form>
      </Modal>

      {/* MODAL 4: Confirmar Baja Definitiva de Restaurante */}
      <Modal
        isOpen={Boolean(deleteTargetClient)}
        onClose={() => setDeleteTargetClient(null)}
        title={
          deleteTargetClient
            ? `Dar de Baja Definitiva — ${deleteTargetClient.name}`
            : "Dar de Baja Restaurante"
        }
        description="Esta acción eliminará el restaurante, sus usuarios de acceso, la vinculación de Meta, sus mesas y su historial de reservas."
      >
        <div className="space-y-4">
          <div className="rounded-xl border border-rose-500/35 bg-rose-500/10 p-3.5 text-xs text-rose-200">
            ¿Estás seguro de que quieres dar de baja definitivamente a{" "}
            <strong className="text-white">{deleteTargetClient?.name}</strong>? Si
            solo quieres pausar el servicio temporalmente sin borrar sus datos,
            puedes usar el botón <strong>«Suspender»</strong>.
          </div>

          <div className="flex items-center justify-end gap-2.5 border-t border-white/10 pt-3">
            <Button
              type="button"
              variant="outline"
              onClick={() => setDeleteTargetClient(null)}
            >
              Cancelar
            </Button>
            <Button
              type="button"
              variant="danger"
              isLoading={isDeletingClient}
              onClick={handleConfirmDeleteClient}
              leftIcon={<Trash2 className="h-4 w-4" />}
            >
              Confirmar Baja Definitiva
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
