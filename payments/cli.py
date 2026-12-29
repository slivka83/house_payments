from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .collector import collect_receipt_charges
from .formatting import render_grid
from .model import Charge
from .months import is_valid_month, month_range
from .parsing import pdf_support_available
from .report import VALUE_FIELDS, render_csv, render_json, render_table
from .settings import (
    DEFAULT_DB_PATH,
    DEFAULT_HOST,
    DEFAULT_MONTHS,
    DEFAULT_PORT,
    DEFAULT_RECEIPTS_DIR,
    DEFAULT_VALUE,
    env_choice,
    env_int,
    env_positive_int,
    env_str,
    load_dotenv,
)
from .store import Store
from .suppliers import scan_suppliers


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("ожидается целое число") from error
    if number < 1:
        raise argparse.ArgumentTypeError("ожидается положительное число")
    return number


def month_argument(value: str) -> str:
    value = value.strip()
    if not is_valid_month(value):
        raise argparse.ArgumentTypeError("месяц должен быть в формате YYYY-MM")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="payments",
        description="Начисления по месяцам и категориям из платёжек в папках поставщиков. "
        "Все параметры можно задавать переменными окружения (PAYMENTS_*) или файлом .env",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    web = subparsers.add_parser(
        "web", help="локальная веб-страница с графиком начислений"
    )
    add_period_options(web, with_force=False)
    add_value_option(web)
    web.add_argument(
        "--host",
        default=env_str("PAYMENTS_HOST", DEFAULT_HOST),
        help="адрес веб-сервера",
    )
    web.add_argument(
        "--port",
        type=int,
        default=env_int("PAYMENTS_PORT", DEFAULT_PORT),
        help="порт веб-сервера",
    )
    web.set_defaults(func=cmd_web)

    months = subparsers.add_parser(
        "months", help="таблица начислений по месяцам и категориям"
    )
    add_period_options(months)
    add_value_option(months)
    add_output_options(months)
    months.set_defaults(func=cmd_months)

    suppliers = subparsers.add_parser(
        "suppliers", help="папки поставщиков в каталоге платёжек"
    )
    suppliers.add_argument(
        "--receipts-dir",
        default=env_str("PAYMENTS_RECEIPTS_DIR", str(DEFAULT_RECEIPTS_DIR)),
        help="корневой каталог с папками поставщиков (по умолчанию data/receipts)",
    )
    suppliers.set_defaults(func=cmd_suppliers)

    return parser


def add_data_options(
    parser: argparse.ArgumentParser, *, with_force: bool = True
) -> None:
    parser.add_argument(
        "--db",
        default=env_str("PAYMENTS_DB", str(DEFAULT_DB_PATH)),
        help="файл БД SQLite с кэшем разбора (по умолчанию data/payments.sqlite)",
    )
    parser.add_argument(
        "--receipts-dir",
        default=env_str("PAYMENTS_RECEIPTS_DIR", str(DEFAULT_RECEIPTS_DIR)),
        help="корневой каталог с папками поставщиков: {каталог}/{поставщик}/**/*.pdf",
    )
    parser.add_argument(
        "--no-cache", action="store_true", help="не читать и не писать кэш"
    )
    if with_force:
        parser.add_argument(
            "--force", action="store_true", help="разобрать PDF заново, игнорируя кэш"
        )


def add_period_options(
    parser: argparse.ArgumentParser, *, with_force: bool = True
) -> None:
    add_data_options(parser, with_force=with_force)
    parser.add_argument(
        "--months",
        type=positive_int,
        default=env_positive_int("PAYMENTS_MONTHS", DEFAULT_MONTHS),
        help="сколько месяцев (по умолчанию 12)",
    )
    parser.add_argument(
        "--end-month",
        type=month_argument,
        default=env_str("PAYMENTS_END_MONTH", "") or None,
        help="последний месяц в формате YYYY-MM (по умолчанию последний месяц в папках)",
    )


def add_value_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--value",
        choices=sorted(VALUE_FIELDS),
        default=env_choice("PAYMENTS_VALUE", VALUE_FIELDS, DEFAULT_VALUE),
        help="показатель: charged — начислено, volume — объём (по умолчанию charged)",
    )


def add_output_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--format",
        choices=("table", "csv", "json"),
        default="table",
        help="формат вывода",
    )
    parser.add_argument("--out", help="файл для записи результата (по умолчанию stdout)")


def collect_rows(args) -> list[Charge] | None:
    if not pdf_support_available():
        print(
            "PDF не разбираются: установите зависимости — "
            "pip install -r requirements.txt (нужен pypdf)",
            file=sys.stderr,
        )
        return None

    def log(supplier, month, note):
        print(f"  {supplier}: {month} {note}", file=sys.stderr)

    with Store(None if args.no_cache else args.db) as store:
        if args.end_month:
            month_list = month_range(args.end_month, args.months)
            print(
                f"Собираю платёжки за {month_list[0]}..{month_list[-1]}...",
                file=sys.stderr,
            )
            rows = collect_receipt_charges(
                args.receipts_dir,
                month_list,
                store=store,
                force=args.force,
                log=log,
            )
        else:
            print("Собираю платёжки из папок...", file=sys.stderr)
            rows = collect_receipt_charges(
                args.receipts_dir, None, store=store, force=args.force, log=log
            )
            available = sorted({row.month for row in rows if row.month})
            selected = set(available[-args.months :])
            rows = [row for row in rows if row.month in selected]
    return rows


def write_output(text: str, path: str | None) -> None:
    if path:
        encoding = "utf-8-sig" if path.endswith(".csv") else "utf-8"
        Path(path).write_text(text, encoding=encoding)
        print(f"Записано в {path}", file=sys.stderr)
    else:
        print(text)


def cmd_web(args) -> int:
    from .web import WebConfig, run_server

    config = WebConfig(
        months=args.months,
        value=args.value,
        end_month=args.end_month,
        db_path=None if args.no_cache else args.db,
        receipts_dir=args.receipts_dir,
        host=args.host,
        port=args.port,
    )
    run_server(config)
    return 0


def cmd_months(args) -> int:
    rows = collect_rows(args)
    if rows is None:
        return 1

    if args.format == "table":
        output = render_table(rows, args.value)
    elif args.format == "csv":
        output = render_csv(rows)
    else:
        output = render_json(rows, args.value)

    try:
        write_output(output, args.out)
    except OSError as error:
        print(f"Не удалось записать результат: {error}", file=sys.stderr)
        return 1
    return 0


def cmd_suppliers(args) -> int:
    suppliers = scan_suppliers(args.receipts_dir)
    if not suppliers:
        print(
            f"В {args.receipts_dir} нет папок поставщиков. Создайте папку с именем поставщика "
            "и положите в неё PDF, например: data/receipts/mosenergosbyt/2026-08.pdf",
            file=sys.stderr,
        )
        return 0

    table: list[list[str]] = []
    for supplier in suppliers:
        months = supplier["months"]
        if len(months) > 1:
            span = f"{months[0]}..{months[-1]}"
        else:
            span = months[0] if months else "—"
        table.append([supplier["label"], str(supplier["files"]), span])

    print(render_grid(["Поставщик", "PDF", "Месяцы"], table))
    return 0


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    _configure_console()
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "web" and not (1 <= args.port <= 65535):
        parser.error("--port должен быть в диапазоне 1..65535")
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("Прервано", file=sys.stderr)
        return 130
    except BrokenPipeError:
        # Вывод перенаправлен в head/less и читатель закрыл поток.
        return 0


def _configure_console() -> None:
    """Не падать на символах вроде «∙», которые не входят в cp1251."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(errors="backslashreplace")
        except (ValueError, OSError):
            pass


if __name__ == "__main__":
    raise SystemExit(main())
