import React from "react";
import Link from "next/link";
import {
  ArrowRight,
  Bot,
  CalendarCheck2,
  CheckCircle2,
  Clock,
  LayoutGrid,
  MessageSquare,
  ShieldCheck,
  Sparkles,
  Utensils,
  Zap,
} from "lucide-react";

const CORE_FEATURES = [
  {
    icon: CalendarCheck2,
    title: "Motor Determinista de Reservas sin Overbooking",
    description:
      "Asignación matemática de turnos, zonas (Terraza, Salón, Barra) y mesas con bloqueo transaccional pesimista (SELECT FOR UPDATE) y alternativas automáticas.",
  },
  {
    icon: Bot,
    title: "Agente IA con RAG de Carta, Precios y Alérgenos",
    description:
      "Responde al instante sobre platos, ingredientes, opciones para celíacos y políticas del local con búsqueda vectorial exacta sin alucinaciones.",
  },
  {
    icon: MessageSquare,
    title: "WhatsApp Cloud API & Instagram Direct 24/7",
    description:
      "Atención omnicanal en menos de 3 segundos con transferencia inteligente a humano (Takeover) y alertas con invitación de calendario (.ics).",
  },
  {
    icon: LayoutGrid,
    title: "Plano Visual Interactivo de Sala (TPV)",
    description:
      "Mapa en tiempo real para jefes de sala y camareros con estados de ocupación en vivo, avisos de alérgenos en mesa y registro de Walk-ins en un clic.",
  },
];

const WORKFLOW_STEPS = [
  {
    step: "01",
    title: "El cliente escribe por WhatsApp o Instagram",
    description:
      "Consulta por mesa para esta noche o pregunta si tenéis opciones sin gluten en la carta.",
  },
  {
    step: "02",
    title: "Playmatic verifica aforo y responde al instante",
    description:
      "El motor comprueba horarios de apertura, capacidad de mesas y bloquea la reserva atómicamente.",
  },
  {
    step: "03",
    title: "Sincronización en vivo en el Dashboard del Local",
    description:
      "La reserva y el aviso de alérgenos aparecen al segundo en el plano de sala sin recargar la pantalla.",
  },
];

export default function CommercialLandingPage() {
  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 selection:bg-blue-600 selection:text-white">
      {/* Top Navigation */}
      <header className="sticky top-0 z-50 border-b border-slate-800/80 bg-slate-950/85 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-blue-600 text-white shadow-lg shadow-blue-600/30">
              <Sparkles className="h-5 w-5" />
            </div>
            <div>
              <span className="text-lg font-extrabold tracking-tight text-white">
                PLAYMATIC
              </span>
              <span className="ml-2 hidden rounded-full border border-blue-500/30 bg-blue-500/10 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-blue-300 sm:inline-block">
                Hospitality AI
              </span>
            </div>
          </div>

          <nav className="hidden items-center gap-8 text-sm font-medium text-slate-300 md:flex">
            <a
              href="#solucion"
              className="transition-colors hover:text-white"
            >
              Solución
            </a>
            <a
              href="#como-funciona"
              className="transition-colors hover:text-white"
            >
              Cómo Funciona
            </a>
            <a
              href="#arquitectura"
              className="transition-colors hover:text-white"
            >
              Tecnología
            </a>
          </nav>

          <div className="flex items-center gap-3">
            <Link
              href="/login"
              className="rounded-lg px-3.5 py-2 text-sm font-semibold text-slate-200 transition-colors hover:bg-slate-800 hover:text-white"
            >
              Acceso Clientes
            </Link>
            <Link
              href="/dashboard/reservations"
              className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white shadow-md shadow-blue-600/25 transition-all hover:bg-blue-500"
            >
              <span>Ir al Panel</span>
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </div>
      </header>

      {/* Hero Section */}
      <section className="relative overflow-hidden pt-16 pb-24 sm:pt-24 sm:pb-32">
        <div className="pointer-events-none absolute inset-x-0 -top-40 -z-10 transform-gpu overflow-hidden blur-3xl">
          <div className="mx-auto aspect-1155/678 w-[68rem] bg-linear-to-tr from-blue-600/30 to-emerald-500/20 opacity-40" />
        </div>

        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="mx-auto max-w-3xl text-center">
            <div className="inline-flex items-center gap-2 rounded-full border border-blue-500/30 bg-blue-500/10 px-3.5 py-1.5 text-xs font-semibold text-blue-300">
              <Zap className="h-3.5 w-3.5 text-blue-400" />
              <span>
                Automatización de Reservas y Atención Omnicanal 24/7 para
                Hostelería
              </span>
            </div>

            <h1 className="mt-6 text-4xl font-extrabold tracking-tight text-white sm:text-6xl">
              Convierte cada mensaje de{" "}
              <span className="bg-linear-to-r from-blue-400 to-emerald-400 bg-clip-text text-transparent">
                WhatsApp e Instagram
              </span>{" "}
              en una mesa reservada
            </h1>

            <p className="mt-6 text-base leading-relaxed text-slate-300 sm:text-lg">
              Playmatic combina un motor determinista de gestión de sala y
              turnos con agentes de IA especializados en hostelería. Atiende a
              tus comensales al segundo, resuelve dudas de carta y alérgenos sin
              errores y llena tu restaurante en piloto automático.
            </p>

            <div className="mt-10 flex flex-col items-center justify-center gap-4 sm:flex-row">
              <Link
                href="/login"
                className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-blue-600 px-6 py-3.5 text-sm font-bold text-white shadow-lg shadow-blue-600/30 transition-all hover:bg-blue-500 sm:w-auto"
              >
                <span>Acceder al Dashboard del Restaurante</span>
                <ArrowRight className="h-4 w-4" />
              </Link>
              <a
                href="#solucion"
                className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-slate-700 bg-slate-900/80 px-6 py-3.5 text-sm font-semibold text-slate-200 transition-colors hover:border-slate-600 hover:bg-slate-800 sm:w-auto"
              >
                <Utensils className="h-4 w-4 text-blue-400" />
                <span>Explorar Plataforma</span>
              </a>
            </div>
          </div>

          {/* Live Metrics Strip */}
          <div className="mt-16 grid grid-cols-2 gap-4 rounded-2xl border border-slate-800/90 bg-slate-900/60 p-6 sm:grid-cols-4 sm:p-8">
            <div className="text-center">
              <p className="text-2xl font-extrabold text-white sm:text-3xl">
                &lt; 2.5s
              </p>
              <p className="mt-1 text-xs font-medium text-slate-400">
                Tiempo medio de respuesta en WhatsApp / IG
              </p>
            </div>
            <div className="text-center">
              <p className="text-2xl font-extrabold text-emerald-400 sm:text-3xl">
                0%
              </p>
              <p className="mt-1 text-xs font-medium text-slate-400">
                Overbooking gracias a bloqueo atómico SQL
              </p>
            </div>
            <div className="text-center">
              <p className="text-2xl font-extrabold text-blue-400 sm:text-3xl">
                24 / 7
              </p>
              <p className="mt-1 text-xs font-medium text-slate-400">
                Recepción de reservas fuera de horario de cocina
              </p>
            </div>
            <div className="text-center">
              <p className="text-2xl font-extrabold text-white sm:text-3xl">
                100%
              </p>
              <p className="mt-1 text-xs font-medium text-slate-400">
                Sincronización SSE en vivo con el plano de sala
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* Core Features Section */}
      <section
        id="solucion"
        className="border-t border-slate-900 bg-slate-950 py-20 sm:py-24"
      >
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="max-w-2xl">
            <span className="text-xs font-bold uppercase tracking-widest text-blue-400">
              Arquitectura SaaS para Hostelería
            </span>
            <h2 className="mt-2 text-2xl font-extrabold text-white sm:text-3xl">
              Diseñado para el ritmo real de un servicio de sala
            </h2>
            <p className="mt-3 text-sm text-slate-400 sm:text-base">
              Olvídate de los teléfonos comunicando en mitad del servicio de
              comidas o cenas. Playmatic gestiona cada solicitud con precisión
              transaccional.
            </p>
          </div>

          <div className="mt-12 grid grid-cols-1 gap-6 md:grid-cols-2">
            {CORE_FEATURES.map((feat) => {
              const Icon = feat.icon;
              return (
                <div
                  key={feat.title}
                  className="rounded-2xl border border-slate-800/90 bg-slate-900/50 p-6 transition-colors hover:border-slate-700"
                >
                  <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-blue-600/15 text-blue-400">
                    <Icon className="h-5 w-5" />
                  </div>
                  <h3 className="mt-4 text-lg font-bold text-white">
                    {feat.title}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-slate-400">
                    {feat.description}
                  </p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* How It Works Section */}
      <section
        id="como-funciona"
        className="border-t border-slate-900 bg-slate-900/30 py-20 sm:py-24"
      >
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="text-center max-w-2xl mx-auto">
            <span className="text-xs font-bold uppercase tracking-widest text-emerald-400">
              Flujo Operativo End-to-End
            </span>
            <h2 className="mt-2 text-2xl font-extrabold text-white sm:text-3xl">
              Del mensaje del comensal al plano de mesas sin intervención manual
            </h2>
          </div>

          <div className="mt-12 grid grid-cols-1 gap-6 md:grid-cols-3">
            {WORKFLOW_STEPS.map((item) => (
              <div
                key={item.step}
                className="relative rounded-2xl border border-slate-800 bg-slate-950/80 p-6"
              >
                <span className="font-mono text-xs font-extrabold text-blue-400">
                  PASO {item.step}
                </span>
                <h3 className="mt-2 text-base font-bold text-white">
                  {item.title}
                </h3>
                <p className="mt-2 text-sm text-slate-400">
                  {item.description}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Enterprise Security & CTA Banner */}
      <section
        id="arquitectura"
        className="border-t border-slate-900 py-20 sm:py-24"
      >
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="flex flex-col items-start justify-between gap-8 rounded-3xl border border-blue-500/30 bg-linear-to-r from-blue-950/70 via-slate-900 to-slate-900 p-8 sm:p-12 lg:flex-row lg:items-center">
            <div className="max-w-2xl space-y-3">
              <div className="inline-flex items-center gap-2 text-xs font-semibold text-blue-300">
                <ShieldCheck className="h-4 w-4 text-emerald-400" />
                <span>
                  Aislamiento Multi-Tenant · Verificación HMAC-SHA256 Meta ·
                  RGPD Ready
                </span>
              </div>
              <h2 className="text-2xl font-extrabold text-white sm:text-3xl">
                ¿Listo para gestionar tu sala en tiempo real?
              </h2>
              <p className="text-sm text-slate-300 sm:text-base">
                Accede al panel de control de tu restaurante para supervisar el
                libro de reservas, el plano interactivo de mesas y las
                conversaciones activas en WhatsApp e Instagram.
              </p>
              <div className="flex flex-wrap items-center gap-4 pt-2 text-xs text-slate-300">
                <span className="inline-flex items-center gap-1.5">
                  <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                  Confirmaciones con calendario .ics
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <Clock className="h-4 w-4 text-blue-400" />
                  Control de turnos de comida y cena
                </span>
              </div>
            </div>

            <div className="flex w-full flex-col gap-3 sm:w-auto sm:flex-row">
              <Link
                href="/login"
                className="inline-flex items-center justify-center gap-2 rounded-xl bg-blue-600 px-6 py-3.5 text-sm font-bold text-white shadow-lg shadow-blue-600/30 transition-all hover:bg-blue-500"
              >
                <span>Iniciar Sesión en Playmatic</span>
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-slate-900 bg-slate-950 py-10 text-xs text-slate-500">
        <div className="mx-auto flex max-w-7xl flex-col items-center justify-between gap-4 px-4 sm:flex-row sm:px-6 lg:px-8">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-blue-500" />
            <span className="font-bold text-slate-300">Playmatic</span>
            <span>· playmatic.es · Málaga, España</span>
          </div>
          <div className="flex items-center gap-6">
            <Link
              href="/login"
              className="transition-colors hover:text-slate-300"
            >
              Acceso Clientes
            </Link>
            <Link
              href="/dashboard/reservations"
              className="transition-colors hover:text-slate-300"
            >
              Dashboard
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
