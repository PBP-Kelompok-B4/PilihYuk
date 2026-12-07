import csv
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Prefetch, Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from product_catalog.models import Product

from .comparison import MAX_COMPARED, comparison_rows
from .forms import CandidateSearchForm, ShelfForm, ShelfItemForm
from .models import MAX_SHELF_ITEMS, SavedShelf, Shelf, ShelfItem

PAGE_SIZE = 12
SHELF_SORTS = {"terbaru": "-updated_at", "populer": "-save_count", "produk": "-item_count"}
MINE_SORTS = {"terbaru": "-updated_at", "nama": "name"}
logger = logging.getLogger(__name__)


def wants_json(request):
    return request.GET.get("format") == "json" or "application/json" in request.headers.get("Accept", "")


def owner_name(user):
    # Email adalah username, jadi jangan pernah ditampilkan ke orang lain.
    return user.first_name or "Pengguna PilihYuk"


def shelves_with_counts():
    active_items = ShelfItem.objects.filter(product__is_active=True).select_related("product")
    return (Shelf.objects.select_related("owner")
            .annotate(item_count=Count("items", filter=Q(items__product__is_active=True), distinct=True),
                      save_count=Count("saves", distinct=True))
            .prefetch_related(Prefetch("items", active_items)).order_by("-updated_at", "-pk"))


def serialize_shelf(shelf):
    return {
        "id": shelf.pk,
        "name": shelf.name,
        "store_context": shelf.store_context,
        "description": shelf.description,
        "is_private": shelf.is_private,
        "owner": owner_name(shelf.owner),
        "item_count": shelf.item_count,
        "save_count": shelf.save_count,
        "url": reverse("shelves:detail", args=[shelf.pk]),
        "updated_at": shelf.updated_at.isoformat(),
    }


def product_card(product):
    return {"id": product.pk, "name": product.product_name, "brand": product.brand,
            "quantity": product.quantity, "image_url": product.image_url}


def shelf_json(pk, status=200):
    return JsonResponse(serialize_shelf(shelves_with_counts().get(pk=pk)), status=status)


def json_errors(form):
    errors = {field: [item["message"] for item in items] for field, items in form.errors.get_json_data().items()}
    return JsonResponse({"errors": errors}, status=400)


def public_shelves(request):
    query = request.GET.get("q", "").strip()
    context = request.GET.get("konteks", "").strip()
    sort = SHELF_SORTS.get(request.GET.get("urutan"), SHELF_SORTS["terbaru"])
    shelves = shelves_with_counts().filter(is_private=False).order_by(sort, "-updated_at", "-pk")
    if query:
        shelves = shelves.filter(Q(name__icontains=query) | Q(store_context__icontains=query)
                                 | Q(description__icontains=query))
    if context:
        shelves = shelves.filter(store_context__icontains=context)
    return query, shelves


def mine_shelves(request):
    query = request.GET.get("q", "").strip()
    sort = MINE_SORTS.get(request.GET.get("urutan"), MINE_SORTS["terbaru"])
    shelves = shelves_with_counts().order_by(sort, "-pk")
    if query:
        shelves = shelves.filter(Q(name__icontains=query) | Q(store_context__icontains=query))
    own = shelves.filter(owner=request.user)
    saved = shelves.filter(saves__user=request.user, is_private=False).exclude(owner=request.user)
    return query, own, saved


def top_shelf():
    return (shelves_with_counts().filter(is_private=False, item_count__gte=2, save_count__gte=1)
            .order_by("-save_count", "-updated_at", "-pk").first())


def saved_ids(request, shelves):
    if not request.user.is_authenticated:
        return set()
    return set(SavedShelf.objects.filter(user=request.user, shelf__in=list(shelves)).values_list("shelf_id", flat=True))


def paginate(request, queryset, param="page"):
    return Paginator(queryset, PAGE_SIZE).get_page(request.GET.get(param))


def shelf_list(request):
    query, shelves = public_shelves(request)
    page = paginate(request, shelves)
    if wants_json(request):
        return JsonResponse({"results": [serialize_shelf(s) for s in page], "page": page.number,
                             "num_pages": page.paginator.num_pages, "count": page.paginator.count})
    context = request.GET.get("konteks", "")
    return render(request, "shelves/list.html", {
        "page": page, "query": query, "context": context, "sort": request.GET.get("urutan") or "terbaru",
        "sorts": [("terbaru", "Terbaru diperbarui"), ("populer", "Populer"), ("produk", "Paling banyak produk")],
        "contexts": ["Minimarket", "Kantor", "Dapur"], "saved_ids": saved_ids(request, page),
        "top": None if query or context else top_shelf(),
    })


@login_required
def shelf_mine(request):
    query, own, saved = mine_shelves(request)
    own, saved = paginate(request, own), paginate(request, saved, "saved_page")
    if wants_json(request):
        return JsonResponse({"own": [serialize_shelf(s) for s in own], "saved": [serialize_shelf(s) for s in saved]})
    return render(request, "shelves/mine.html", {"own": own, "saved": saved, "query": query,
                                                 "saved_ids": {shelf.pk for shelf in saved},
                                                 "sort": request.GET.get("urutan") or "terbaru"})


def visible_shelf(request, pk):
    shelf = get_object_or_404(shelves_with_counts(), pk=pk)
    if shelf.is_private and shelf.owner_id != request.user.pk:
        raise Http404  # 404, bukan 403, supaya orang lain tidak tahu shelf ini ada
    return shelf


def comparison_data(request, shelf, chosen):
    products = [i.product for i in shelf.items.select_related("product").filter(product__is_active=True)]
    compared = [p for p in products if str(p.pk) in chosen][:MAX_COMPARED] or products[:MAX_COMPARED]
    use_preferences = request.user.is_authenticated and request.GET.get("preferensi") != "0"
    preferences = list(request.user.nutrition_preferences.all()) if use_preferences else []
    rows = comparison_rows(compared, preferences)
    is_saved = request.user.is_authenticated and shelf.saves.filter(user=request.user).exists()
    return products, compared, rows, is_saved


def detail_json(shelf, products, compared, rows, is_saved):
    return {**serialize_shelf(shelf), "products": [product_card(p) for p in products],
            "compared": [p.pk for p in compared], "rows": rows, "saved": is_saved}


def duplicate_shelf(source, user):
    copy = Shelf.objects.create(
        owner=user, name=f"{source.name} (salinan)"[:Shelf._meta.get_field("name").max_length],
        store_context=source.store_context, description=source.description, notes=source.notes, is_private=True)
    ShelfItem.objects.bulk_create(ShelfItem(shelf=copy, product=item.product, position=item.position)
                                  for item in source.items.all())
    return copy


@login_required
@require_POST
@transaction.atomic
def shelf_duplicate(request, pk):
    copy = duplicate_shelf(visible_shelf(request, pk), request.user)
    messages.success(request, "Salinan shelf dibuat sebagai shelf privat. Ubah sesukamu.")
    return redirect("shelves:edit", copy.pk)


def move_item(shelf, product_id, step):
    items = list(shelf.items.all())
    index = next((i for i, item in enumerate(items) if item.product_id == product_id), None)
    if index is None:
        raise Http404
    target = index + step
    if 0 <= target < len(items):
        items[index], items[target] = items[target], items[index]
        for position, item in enumerate(items):
            item.position = position
        ShelfItem.objects.bulk_update(items, ["position"])
        shelf.save(update_fields=["updated_at"])


@login_required
@require_POST
@transaction.atomic
def shelf_item_move(request, pk, product_id):
    shelf = get_object_or_404(Shelf.objects.select_for_update(), pk=pk, owner=request.user)
    move_item(shelf, product_id, -1 if request.POST.get("arah") == "naik" else 1)
    return redirect(reverse("shelves:edit", args=[pk]) + "#produk")


@login_required
@require_POST
def shelf_visibility(request, pk):
    shelf = get_object_or_404(Shelf, pk=pk, owner=request.user)
    shelf.is_private = not shelf.is_private
    shelf.save(update_fields=["is_private", "updated_at"])
    messages.success(request, "Shelf sekarang privat." if shelf.is_private else "Shelf sekarang publik.")
    return redirect("shelves:edit", pk)


def shelf_export(request, pk):
    shelf = visible_shelf(request, pk)
    _, compared, rows, _ = comparison_data(request, shelf, request.GET.getlist("banding"))
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="shelf-{shelf.pk}.csv"'
    response.write("﻿")  # BOM so spreadsheet apps read the text as UTF-8
    writer = csv.writer(response)
    writer.writerow(["Kriteria", *(p.product_name for p in compared)])
    for row in rows:
        writer.writerow([row["label"], *("Tidak diketahui" if c["value"] in (None, "") else c["value"]
                                          for c in row["cells"])])
    return response


def shelf_detail(request, pk):
    shelf = visible_shelf(request, pk)
    products, compared, rows, is_saved = comparison_data(request, shelf, request.GET.getlist("banding"))
    if wants_json(request):
        return JsonResponse(detail_json(shelf, products, compared, rows, is_saved))
    context = {"shelf": shelf, "products": products, "compared": compared, "rows": rows,
               "max_compared": MAX_COMPARED, "preferred_rows": [r for r in rows if r.get("preferred")],
               "preferences_off": request.GET.get("preferensi") == "0",
               "needs_data": any(c["value"] in (None, "", "unknown") for r in rows for c in r["cells"])}
    if request.GET.get("partial"):
        return render(request, "shelves/_comparison.html", context)
    return render(request, "shelves/detail.html", {
        **context, "is_owner": shelf.owner_id == request.user.pk, "owner_name": owner_name(shelf.owner),
        "is_saved": is_saved,
    })


@login_required
def shelf_create(request):
    form = ShelfForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        shelf = form.save(commit=False)
        shelf.owner = request.user
        shelf.save()
        if wants_json(request):
            return shelf_json(shelf.pk, status=201)
        messages.success(request, "Shelf dibuat. Tambahkan produk untuk mulai membandingkan.")
        return redirect("shelves:detail", pk=shelf.pk)
    if request.method == "POST" and wants_json(request):
        return json_errors(form)
    return render(request, "shelves/form.html", {"form": form})


@login_required
def shelf_edit(request, pk):
    shelf = get_object_or_404(Shelf, pk=pk, owner=request.user)
    form = ShelfForm(request.POST or None, instance=shelf)
    if request.method == "POST" and form.is_valid():
        form.save()
        if wants_json(request):
            return shelf_json(shelf.pk)
        messages.success(request, "Perubahan shelf disimpan.")
        return redirect("shelves:detail", pk=shelf.pk)
    if request.method == "POST" and wants_json(request):
        return json_errors(form)
    return render(request, "shelves/form.html", {
        "form": form, "shelf": shelf, "items": shelf.items.select_related("product"),
        "search_form": CandidateSearchForm(), "max_items": MAX_SHELF_ITEMS,
    })


@login_required
@require_POST
def shelf_delete(request, pk):
    shelf = get_object_or_404(Shelf, pk=pk, owner=request.user)
    shelf.delete()
    if wants_json(request):
        return JsonResponse({"id": pk, "deleted": True})
    messages.success(request, f"Shelf \"{shelf.name}\" dihapus.")
    return redirect("shelves:mine")


@login_required
def shelf_candidates(request, pk):
    shelf = get_object_or_404(Shelf, pk=pk, owner=request.user)
    form = CandidateSearchForm(request.GET)
    query = form.cleaned_data["q"].strip() if form.is_valid() else ""
    products = Product.objects.filter(is_active=True).order_by("product_name", "pk")
    if query:
        products = products.filter(Q(product_name__icontains=query) | Q(brand__icontains=query))
    in_shelf = set(shelf.items.values_list("product_id", flat=True))
    page = paginate(request, products)
    return JsonResponse({"results": [{**product_card(p), "in_shelf": p.pk in in_shelf} for p in page],
                         "page": page.number, "num_pages": page.paginator.num_pages, "count": page.paginator.count})


@login_required
@require_POST
@transaction.atomic
def shelf_item_add(request, pk):
    shelf = get_object_or_404(Shelf.objects.select_for_update(), pk=pk, owner=request.user)
    form = ShelfItemForm(request.POST, shelf=shelf)
    if form.is_valid():
        try:
            with transaction.atomic():
                item = form.save()
        except IntegrityError:
            logger.warning("Duplicate product %s on shelf %s", form.cleaned_data["product"].pk, shelf.pk)
            form.add_error("product", "Produk ini sudah ada di shelf.")
    if not form.errors:
        shelf.save(update_fields=["updated_at"])
        if wants_json(request):
            return JsonResponse({"product": product_card(item.product), "item_count": shelf.items.count()}, status=201)
        messages.success(request, "Produk ditambahkan ke shelf.")
    else:
        error = " ".join(message for messages_ in form.errors.values() for message in messages_)
        if wants_json(request):
            return JsonResponse({"error": error}, status=400)
        messages.error(request, error)
    return redirect("shelves:edit", pk=shelf.pk)


@login_required
@require_POST
def shelf_item_remove(request, pk, product_id):
    shelf = get_object_or_404(Shelf, pk=pk, owner=request.user)
    get_object_or_404(ShelfItem, shelf=shelf, product_id=product_id).delete()
    shelf.save(update_fields=["updated_at"])
    if wants_json(request):
        return JsonResponse({"item_count": shelf.items.count()})
    messages.success(request, "Produk dikeluarkan dari shelf.")
    return redirect("shelves:edit", pk=shelf.pk)


@login_required
@require_POST
def shelf_save(request, pk):
    shelf = get_object_or_404(Shelf, pk=pk)
    if shelf.is_private and shelf.owner_id != request.user.pk:
        raise Http404
    saved = request.POST.get("saved") == "1"
    if saved:
        SavedShelf.objects.get_or_create(user=request.user, shelf=shelf)
    else:
        SavedShelf.objects.filter(user=request.user, shelf=shelf).delete()
    if wants_json(request):
        return JsonResponse({"saved": saved, "save_count": shelf.saves.count()})
    messages.success(request, "Shelf disimpan ke Shelf Saya." if saved else "Shelf dihapus dari Shelf Saya.")
    next_url = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(next_url, {request.get_host()}, request.is_secure()):
        return redirect(next_url)
    return redirect("shelves:detail", pk=shelf.pk)
