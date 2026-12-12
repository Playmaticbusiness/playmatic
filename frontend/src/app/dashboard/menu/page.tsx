"use client";

import React, { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  Pencil,
  Plus,
  Search,
  Sparkles,
  Trash2,
  UtensilsCrossed,
} from "lucide-react";
import { playmaticApi } from "@/lib/api";
import { useDashboardContext } from "@/lib/dashboardContext";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Modal } from "@/components/ui/Modal";

export interface MenuKnowledgeItem {
  id: string;
  name: string;
  category:
    | "Entrantes"
    | "Principales"
    | "Pastas & Risottos"
    | "Postres"
    | "Bodega";
  price: string;
  description: string;
  allergens: string[];
  is_celiac_safe: boolean;
  is_vegan: boolean;
  available: boolean;
}

const ALLERGEN_OPTIONS = [
  "Gluten",
  "Lácteos",
  "Huevo",
  "Frutos de cáscara",
  "Crustáceos",
  "Pescado",
  "Soja",
  "Sulfitos",
  "Sésamo",
];

const DEFAULT_MENU_ITEMS: MenuKnowledgeItem[] = [
  {
    id: "dish-1",
    name: "Rigatoni alla Carbonara Tradizionale",
    category: "Pastas & Risottos",
    price: "16,90 €",
    description:
      "Guanciale crujiente de Lacio, yema de huevo campero pasteurizada, Pecorino Romano DOP y pimienta negra recién molida. Opción con pasta sin gluten bajo petición.",
    allergens: ["Gluten", "Huevo", "Lácteos"],
    is_celiac_safe: true,
    is_vegan: false,
    available: true,
  },
  {
    id: "dish-2",
    name: "Risotto Tartufato & Boletus Edulis",
    category: "Pastas & Risottos",
    price: "19,50 €",
    description:
      "Arroz Carnaroli cremoso con boletus silvestres salteados, crema de trufa negra de temporada y lascas de Parmigiano Reggiano 24 meses.",
    allergens: ["Lácteos"],
    is_celiac_safe: true,
    is_vegan: false,
    available: true,
  },
  {
    id: "dish-3",
    name: "Burrata Pugliese con Tomate Confitado y Pesto de Pistacho",
    category: "Entrantes",
    price: "15,80 €",
    description:
      "Burrata fresca de 250g servida sobre carpaccio de tomate raff, albahaca fresca y pesto artesano de pistacho tostado.",
    allergens: ["Lácteos", "Frutos de cáscara"],
    is_celiac_safe: true,
    is_vegan: false,
    available: true,
  },
  {
    id: "dish-4",
    name: "Solomillo al Foie con Reducción de Pedro Ximénez",
    category: "Principales",
    price: "25,90 €",
    description:
      "Solomillo de ternera a la brasa coronado con medallón de foie fresco a la plancha y salsa reducida de vino dulce Pedro Ximénez.",
    allergens: ["Sulfitos", "Lácteos"],
    is_celiac_safe: true,
    is_vegan: false,
    available: true,
  },
  {
    id: "dish-5",
    name: "Tiramisù Artigianale al Mascarpone",
    category: "Postres",
    price: "7,90 €",
    description:
      "Bizcocho savoiardi empapado en espresso arábica 100%, crema montada de mascarpone y cacao puro alcalinizado.",
    allergens: ["Gluten", "Huevo", "Lácteos"],
    is_celiac_safe: false,
    is_vegan: false,
    available: true,
  },
];

export default function MenuAndAllergensPage() {
  const { tenant, refreshTenant } = useDashboardContext();

  const initialItems = useMemo<MenuKnowledgeItem[]>(() => {
    const saved = tenant?.settings?.menu_knowledge_items;
    if (Array.isArray(saved) && saved.length > 0) {
      return saved as MenuKnowledgeItem[];
    }
    return DEFAULT_MENU_ITEMS;
  }, [tenant]);

  const [items, setItems] = useState<MenuKnowledgeItem[]>(initialItems);

  useEffect(() => {
    const saved = tenant?.settings?.menu_knowledge_items;
    if (Array.isArray(saved) && saved.length > 0) {
      setItems(saved as MenuKnowledgeItem[]);
    }
  }, [tenant?.settings?.menu_knowledge_items]);
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedCategory, setSelectedCategory] = useState<string>("Todas");
  const [onlyCeliacSafe, setOnlyCeliacSafe] = useState(false);
  const [onlySoldOut, setOnlySoldOut] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);

  // Create / Edit Dish Modal
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingDishId, setEditingDishId] = useState<string | null>(null);
  const [dishName, setDishName] = useState("");
  const [dishCategory, setDishCategory] =
    useState<MenuKnowledgeItem["category"]>("Principales");
  const [dishPrice, setDishPrice] = useState("18,50 €");
  const [dishDescription, setDishDescription] = useState("");
  const [dishAllergens, setDishAllergens] = useState<string[]>([]);
  const [dishCeliacSafe, setDishCeliacSafe] = useState(false);
  const [dishVegan, setDishVegan] = useState(false);

  const resetDishForm = () => {
    setEditingDishId(null);
    setDishName("");
    setDishCategory("Principales");
    setDishPrice("18,50 €");
    setDishDescription("");
    setDishAllergens([]);
    setDishCeliacSafe(false);
    setDishVegan(false);
  };

  const openCreateModal = () => {
    resetDishForm();
    setIsModalOpen(true);
  };

  const openEditModal = (dish: MenuKnowledgeItem) => {
    setEditingDishId(dish.id);
    setDishName(dish.name);
    setDishCategory(dish.category);
    setDishPrice(dish.price);
    setDishDescription(dish.description);
    setDishAllergens([...dish.allergens]);
    setDishCeliacSafe(dish.is_celiac_safe);
    setDishVegan(dish.is_vegan);
    setIsModalOpen(true);
  };

  const closeModal = () => {
    setIsModalOpen(false);
    resetDishForm();
  };

  const filteredItems = useMemo(() => {
    return items.filter((item) => {
      if (selectedCategory !== "Todas" && item.category !== selectedCategory) {
        return false;
      }
      if (onlyCeliacSafe && !item.is_celiac_safe) {
        return false;
      }
      if (onlySoldOut && item.available !== false) {
        return false;
      }
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        const matchesName = item.name.toLowerCase().includes(q);
        const matchesDesc = item.description.toLowerCase().includes(q);
        const matchesAllergen = item.allergens.some((a) =>
          a.toLowerCase().includes(q)
        );
        return matchesName || matchesDesc || matchesAllergen;
      }
      return true;
    });
  }, [items, selectedCategory, onlyCeliacSafe, onlySoldOut, searchQuery]);

  const persistMenuToTenant = async (nextItems: MenuKnowledgeItem[]) => {
    setIsSaving(true);
    setSavedNotice(null);
    try {
      await playmaticApi.settings.updateTenant({
        settings: {
          ...(tenant?.settings || {}),
          menu_knowledge_items: nextItems,
        },
      });
      await refreshTenant();
      setSavedNotice(
        "Carta y fichas de alérgenos sincronizadas correctamente."
      );
      setTimeout(() => setSavedNotice(null), 4000);
    } finally {
      setIsSaving(false);
    }
  };

  const handleSaveDish = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!dishName.trim()) return;

    const dishFields = {
      name: dishName.trim(),
      category: dishCategory,
      price: dishPrice.trim() || "Consultar",
      description: dishDescription.trim(),
      allergens: dishAllergens,
      is_celiac_safe: dishCeliacSafe,
      is_vegan: dishVegan,
    };

    const next: MenuKnowledgeItem[] = editingDishId
      ? items.map((item) =>
          item.id === editingDishId ? { ...item, ...dishFields } : item
        )
      : [
          {
            id: `dish-${Date.now()}`,
            ...dishFields,
            available: true,
          },
          ...items,
        ];

    setItems(next);
    closeModal();
    await persistMenuToTenant(next);
  };

  const handleToggleAvailability = async (id: string) => {
    const next = items.map((item) =>
      item.id === id ? { ...item, available: !item.available } : item
    );
    setItems(next);
    await persistMenuToTenant(next);
  };

  const handleRestoreAllAvailable = async () => {
    const next = items.map((item) => ({ ...item, available: true }));
    setItems(next);
    setOnlySoldOut(false);
    await persistMenuToTenant(next);
  };

  const handleDeleteDish = async (id: string) => {
    const next = items.filter((item) => item.id !== id);
    setItems(next);
    await persistMenuToTenant(next);
  };

  const toggleAllergenSelection = (allergen: string) => {
    setDishAllergens((prev) =>
      prev.includes(allergen)
        ? prev.filter((a) => a !== allergen)
        : [...prev, allergen]
    );
  };

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="font-display text-lg font-extrabold uppercase tracking-wider text-white sm:text-2xl">
              Carta y Alérgenos
            </h1>
          </div>
          <p className="mt-1 text-sm text-zinc-400">
            Fichas técnicas de platos, ingredientes e intolerancias disponibles
            para consulta en Instagram Direct y WhatsApp.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <Button
            variant="primary"
            size="md"
            onClick={openCreateModal}
            leftIcon={<Plus className="h-4 w-4" />}
          >
            Añadir Plato / Referencia
          </Button>
        </div>
      </div>

      {savedNotice && (
        <div className="flex items-center gap-2.5 rounded-2xl border border-emerald-500/35 bg-emerald-500/12 px-4 py-3 text-xs font-semibold text-emerald-300">
          <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
          <span>{savedNotice}</span>
        </div>
      )}

      {/* Summary Banner */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <div className="playmatic-glass playmatic-glass-interactive rounded-2xl p-5">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
              Platos Indexados en RAG
            </span>
            <BookOpen className="h-4 w-4 text-[#00f2fe]" />
          </div>
          <p className="mt-2 font-display text-3xl font-extrabold text-white">
            {items.length}
          </p>
          <p className="mt-0.5 text-xs text-zinc-500">
            Disponibles hoy: {items.filter((i) => i.available).length}
          </p>
        </div>

        <div className="playmatic-glass playmatic-glass-interactive rounded-2xl p-5">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
              Aptos para Celíacos
            </span>
            <Sparkles className="h-4 w-4 text-emerald-400" />
          </div>
          <p className="mt-2 font-display text-3xl font-extrabold text-emerald-400">
            {items.filter((i) => i.is_celiac_safe).length}
          </p>
          <p className="mt-0.5 text-xs text-zinc-500">
            Sin gluten o adaptables en cocina
          </p>
        </div>

        <div className="playmatic-glass playmatic-glass-interactive rounded-2xl p-5">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">
              Agotados en Cocina Hoy (86)
            </span>
            <AlertTriangle className="h-4 w-4 text-amber-400" />
          </div>
          <div className="mt-2 flex items-baseline justify-between">
            <p className="font-display text-3xl font-extrabold text-amber-400">
              {items.filter((i) => !i.available).length}
            </p>
            {items.some((i) => !i.available) && (
              <button
                type="button"
                disabled={isSaving}
                onClick={handleRestoreAllAvailable}
                className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-semibold text-emerald-300 transition-colors hover:bg-emerald-500/20"
              >
                Reponer todos hoy
              </button>
            )}
          </div>
          <p className="mt-0.5 text-xs text-zinc-500">
            El asistente deja de recomendarlos al instante
          </p>
        </div>
      </div>

      {/* Search & Category Filter Bar */}
      <div className="playmatic-glass flex flex-col gap-3 rounded-2xl p-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-wrap items-center gap-1.5">
          {[
            "Todas",
            "Entrantes",
            "Pastas & Risottos",
            "Principales",
            "Postres",
            "Bodega",
          ].map((cat) => (
            <button
              key={cat}
              type="button"
              onClick={() => setSelectedCategory(cat)}
              className={`rounded-xl px-3 py-1.5 text-xs font-semibold transition-all ${
                selectedCategory === cat
                  ? "bg-[#00f2fe]/15 text-[#00f2fe] ring-1 ring-[#00f2fe]/40"
                  : "bg-white/5 text-zinc-400 hover:bg-white/10 hover:text-white"
              }`}
            >
              {cat}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-white/10 bg-[#121316] px-3 py-1.5 text-xs font-medium text-zinc-300">
            <input
              type="checkbox"
              checked={onlySoldOut}
              onChange={(e) => setOnlySoldOut(e.target.checked)}
              className="rounded border-white/20 bg-[#121316] text-amber-400"
            />
            <span>Agotados hoy ({items.filter((i) => !i.available).length})</span>
          </label>

          <label className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-white/10 bg-[#121316] px-3 py-1.5 text-xs font-medium text-zinc-300">
            <input
              type="checkbox"
              checked={onlyCeliacSafe}
              onChange={(e) => setOnlyCeliacSafe(e.target.checked)}
              className="rounded border-white/20 bg-[#121316] text-[#00f2fe]"
            />
            <span>Solo aptos celíacos</span>
          </label>

          <div className="flex h-9 min-w-[230px] flex-1 items-center gap-2 rounded-xl border border-white/10 bg-[#121316] px-3 focus-within:border-[#00f2fe] sm:flex-initial">
            <Search className="h-4 w-4 shrink-0 text-zinc-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Buscar plato, ingrediente o alérgeno..."
              className="w-full min-w-0 bg-transparent text-xs text-white placeholder:text-zinc-500 focus:outline-none"
            />
          </div>
        </div>
      </div>

      {/* Dish Cards Grid */}
      {filteredItems.length === 0 ? (
        <div className="playmatic-glass flex flex-col items-center justify-center rounded-2xl py-16 text-center">
          <UtensilsCrossed className="h-8 w-8 text-zinc-500" />
          <p className="mt-3 font-display text-sm font-bold uppercase tracking-wider text-white">
            No se encontraron platos con ese filtro
          </p>
          <p className="mt-1 text-xs text-zinc-400">
            Prueba a limpiar la búsqueda o añade una nueva referencia a la
            carta.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {filteredItems.map((dish) => (
            <div
              key={dish.id}
              className={`playmatic-glass playmatic-glass-interactive flex flex-col justify-between rounded-2xl p-5 ${
                dish.available ? "" : "opacity-60"
              }`}
            >
              <div>
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <span className="inline-block rounded-md border border-[#00f2fe]/25 bg-[#00f2fe]/10 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-[#00f2fe]">
                      {dish.category}
                    </span>
                    <h3 className="mt-1.5 text-base font-bold text-white">
                      {dish.name}
                    </h3>
                  </div>
                  <span className="shrink-0 rounded-xl border border-white/12 bg-[#121316] px-2.5 py-1 font-mono text-xs font-bold text-[#00f2fe]">
                    {dish.price}
                  </span>
                </div>

                <p className="mt-2 text-xs leading-relaxed text-zinc-400">
                  {dish.description}
                </p>

                {/* Dietary & Allergen Badges */}
                <div className="mt-3.5 flex flex-wrap items-center gap-1.5">
                  {dish.is_celiac_safe && (
                    <Badge variant="success">Apto Celíacos / Sin Gluten</Badge>
                  )}
                  {dish.is_vegan && <Badge variant="info">Opción Vegana</Badge>}
                  {dish.allergens.map((allergen) => (
                    <span
                      key={allergen}
                      className="inline-flex items-center gap-1 rounded-md border border-amber-500/35 bg-amber-500/12 px-2 py-0.5 text-[11px] font-medium text-amber-200"
                    >
                      <AlertTriangle className="h-3 w-3 text-amber-400" />
                      {allergen}
                    </span>
                  ))}
                </div>
              </div>

              <div className="mt-4 flex items-center justify-between border-t border-white/8 pt-3">
                <button
                  type="button"
                  disabled={isSaving}
                  onClick={() => handleToggleAvailability(dish.id)}
                  className={`inline-flex items-center gap-2 rounded-xl border px-3 py-1.5 text-xs font-semibold transition-all ${
                    dish.available
                      ? "border-emerald-500/35 bg-emerald-500/12 text-emerald-300 hover:bg-emerald-500/20"
                      : "border-rose-500/40 bg-rose-500/15 text-rose-300 hover:bg-rose-500/25"
                  }`}
                >
                  <span
                    className={`h-2 w-2 rounded-full ${
                      dish.available ? "bg-emerald-400" : "bg-rose-400"
                    }`}
                  />
                  {dish.available
                    ? "Disponible hoy (Marcar Agotado)"
                    : "AGOTADO HOY (Clic para Reponer)"}
                </button>

                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    disabled={isSaving}
                    onClick={() => openEditModal(dish)}
                    className="inline-flex items-center gap-1 rounded-lg p-1.5 text-xs text-zinc-500 transition-colors hover:bg-[#00f2fe]/15 hover:text-[#00f2fe]"
                    title="Editar plato"
                    aria-label={`Editar ${dish.name}`}
                  >
                    <Pencil className="h-4 w-4" />
                  </button>
                  <button
                    type="button"
                    disabled={isSaving}
                    onClick={() => handleDeleteDish(dish.id)}
                    className="inline-flex items-center gap-1 rounded-lg p-1.5 text-xs text-zinc-500 transition-colors hover:bg-rose-500/15 hover:text-rose-400"
                    title="Eliminar plato de la base de conocimiento"
                    aria-label={`Eliminar ${dish.name}`}
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Modal: Crear / Editar Plato */}
      <Modal
        isOpen={isModalOpen}
        onClose={closeModal}
        title={editingDishId ? "Editar Plato de la Carta" : "Añadir Plato a la Carta"}
        description={
          editingDishId
            ? "Actualiza los ingredientes, precio o alérgenos del plato en la base de conocimiento."
            : "Registra los ingredientes y alérgenos para responder consultas de clientes."
        }
      >
        <form onSubmit={handleSaveDish} className="space-y-4">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div className="sm:col-span-2">
              <Input
                label="Nombre del plato"
                required
                placeholder="Ej. Ravioli de Bogavante"
                value={dishName}
                onChange={(e) => setDishName(e.target.value)}
              />
            </div>
            <Input
              label="Precio PVP"
              required
              placeholder="21,50 €"
              value={dishPrice}
              onChange={(e) => setDishPrice(e.target.value)}
            />
          </div>

          <div className="space-y-1.5">
            <label className="block text-xs font-semibold uppercase tracking-wider text-zinc-300">
              Categoría de la carta
            </label>
            <select
              value={dishCategory}
              onChange={(e) =>
                setDishCategory(e.target.value as MenuKnowledgeItem["category"])
              }
              className="block w-full rounded-xl border border-white/10 bg-[#121316] px-3 py-2.5 text-sm text-white focus:border-[#00f2fe] focus:outline-none"
            >
              <option value="Entrantes">Entrantes</option>
              <option value="Pastas & Risottos">Pastas &amp; Risottos</option>
              <option value="Principales">Principales</option>
              <option value="Postres">Postres</option>
              <option value="Bodega">Bodega</option>
            </select>
          </div>

          <div className="space-y-1.5">
            <label className="block text-xs font-semibold uppercase tracking-wider text-zinc-300">
              Ingredientes y notas de preparación
            </label>
            <textarea
              rows={3}
              required
              value={dishDescription}
              onChange={(e) => setDishDescription(e.target.value)}
              placeholder="Describe los ingredientes principales y posibles adaptaciones por intolerancias..."
              className="block w-full rounded-xl border border-white/10 bg-[#121316] px-3.5 py-2 text-sm text-white placeholder:text-zinc-500 focus:border-[#00f2fe] focus:outline-none"
            />
          </div>

          <div className="space-y-2">
            <label className="block text-xs font-semibold uppercase tracking-wider text-zinc-300">
              Alérgenos presentes
            </label>
            <div className="flex flex-wrap gap-2">
              {ALLERGEN_OPTIONS.map((allergen) => {
                const active = dishAllergens.includes(allergen);
                return (
                  <button
                    key={allergen}
                    type="button"
                    onClick={() => toggleAllergenSelection(allergen)}
                    className={`rounded-xl border px-2.5 py-1 text-xs font-medium transition-colors ${
                      active
                        ? "border-amber-400/60 bg-amber-500/20 text-amber-200"
                        : "border-white/10 bg-white/5 text-zinc-400 hover:bg-white/10"
                    }`}
                  >
                    {allergen}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-4 pt-1">
            <label className="inline-flex items-center gap-2 text-xs font-medium text-zinc-300">
              <input
                type="checkbox"
                checked={dishCeliacSafe}
                onChange={(e) => setDishCeliacSafe(e.target.checked)}
                className="rounded border-white/20 bg-[#121316] text-[#00f2fe]"
              />
              <span>Apto para celíacos (o adaptable sin gluten)</span>
            </label>
            <label className="inline-flex items-center gap-2 text-xs font-medium text-zinc-300">
              <input
                type="checkbox"
                checked={dishVegan}
                onChange={(e) => setDishVegan(e.target.checked)}
                className="rounded border-white/20 bg-[#121316] text-[#00f2fe]"
              />
              <span>Apto para veganos</span>
            </label>
          </div>

          <div className="flex items-center justify-end gap-2.5 border-t border-white/10 pt-4">
            <Button
              type="button"
              variant="outline"
              onClick={closeModal}
            >
              Cancelar
            </Button>
            <Button type="submit" variant="primary" isLoading={isSaving}>
              {editingDishId ? "Guardar Cambios" : "Guardar en Carta RAG"}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
