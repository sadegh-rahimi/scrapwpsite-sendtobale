from sources_config import SOURCES
from database import save_product

from importers.parisamakeup import ParisaMakeupImporter
from importers.lilium_gallery import LiliumGalleryImporter
from importers.behsimastore import BehsimaStoreImporter
from importers.arayeshi_sahar import ArayeshiSaharImporter


IMPORTER_CLASSES = {
    "parisamakeup": ParisaMakeupImporter,
    "lilium_gallery": LiliumGalleryImporter,
    "behsimastore": BehsimaStoreImporter,
    "arayeshi_sahar": ArayeshiSaharImporter,
}


def import_site(importer, source):
    print(f"شروع import سایت: {source['key']}")

    limit = source.get("limit")
    products = importer.fetch_products(limit=limit)

    print(f"تعداد محصول خوانده‌شده: {len(products)}")

    for raw_product in products:
        normalized = importer.normalize_product(raw_product)
        save_product(normalized)

        gallery_count = len(normalized.get("gallery_images", []))

        print(
            "saved/updated:",
            normalized["source_site"],
            "-",
            normalized["product_name"],
            f"| gallery_images={gallery_count}"
        )

    print(f"پایان import سایت: {source['key']}")


def main():
    for source in SOURCES:
        if not source["enabled"]:
            print(f"رد شد (غیرفعال): {source['key']}")
            continue

        importer_name = source["importer"]
        importer_class = IMPORTER_CLASSES[importer_name]

        importer = importer_class(
            api_url=source["api_url"],
            site_name=source["site_name"]
        )

        import_site(importer, source)


if __name__ == "__main__":
    main()