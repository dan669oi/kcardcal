#include "kcardcalplugin.h"

#include <KCalendarCore/MemoryCalendar>
#include <KCalendarCore/ICalFormat>
#include <KCalendarCore/Event>
#include <KCalendarCore/Recurrence>

#include <QColor>
#include <QCryptographicHash>
#include <QDir>
#include <QDirIterator>
#include <QFile>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QTimeZone>

KCardCalPlugin::KCardCalPlugin(QObject *parent)
    : CalendarEvents::CalendarEventsPlugin(parent)
{
    refreshWatchPaths();

    connect(&m_watcher, &QFileSystemWatcher::directoryChanged, this, [this]() {
        refreshWatchPaths();
        if (m_lastStart.isValid() && m_lastEnd.isValid()) {
            loadEventsForDateRange(m_lastStart, m_lastEnd);
        }
    });
}

bool KCardCalPlugin::showEvent(const QString &uid)
{
    // Očekávaný formát uid: "kcardcal|YYYY-MM-DD|event_uid"
    const QStringList parts = uid.split(QLatin1Char('|'));
    QStringList args = {QStringLiteral("--mode"), QStringLiteral("calendar")};
    if (parts.size() >= 3 && parts.at(0) == QStringLiteral("kcardcal")) {
        if (!parts.at(1).isEmpty()) {
            args << QStringLiteral("--date") << parts.at(1);
        }
        const QString evUid = parts.mid(2).join(QStringLiteral("|"));
        if (!evUid.isEmpty()) {
            args << QStringLiteral("--uid") << evUid;
        }
    }
    QStringList pyArgs = {QStringLiteral("/opt/kcardcal/main.py")};
    pyArgs.append(args);
    return QProcess::startDetached(QStringLiteral("python3"), pyArgs);
}

QString KCardCalPlugin::resolveCalendarsDir() const
{
    QString dataDir = QDir::homePath() + QStringLiteral("/.local/share/icloud-sync");
    QFile cfgFile(QDir::homePath() + QStringLiteral("/.config/kcardcal/config.json"));
    if (cfgFile.open(QIODevice::ReadOnly)) {
        const auto obj = QJsonDocument::fromJson(cfgFile.readAll()).object();
        if (obj.contains(QStringLiteral("data_dir"))) {
            dataDir = obj.value(QStringLiteral("data_dir")).toString();
        }
    }
    return dataDir + QStringLiteral("/calendars");
}

QMap<QString, QString> KCardCalPlugin::loadColorMap(const QString &sectionKey) const
{
    QMap<QString, QString> map;
    QFile cfgFile(QDir::homePath() + QStringLiteral("/.config/kcardcal/config.json"));
    if (cfgFile.open(QIODevice::ReadOnly)) {
        const auto cols = QJsonDocument::fromJson(cfgFile.readAll())
                              .object()
                              .value(sectionKey)
                              .toObject();
        for (auto it = cols.begin(); it != cols.end(); ++it) {
            map.insert(it.key().toLower(), it.value().toString());
        }
    }
    return map;
}

QString KCardCalPlugin::resolveCalendarColor(const QString &calDirPath, const QString &calId, const QString &calName, const QMap<QString, QString> &customColors) const
{
    const QString lowerId = calId.toLower();
    if (customColors.contains(lowerId)) {
        return customColors.value(lowerId);
    }

    QFile colorFile(calDirPath + QStringLiteral("/color"));
    if (colorFile.open(QIODevice::ReadOnly)) {
        const QString c = QString::fromUtf8(colorFile.readAll()).trimmed().left(7);
        if (c.startsWith(QLatin1Char('#'))) {
            return c;
        }
    }

    const QString lowerName = calName.toLower();
    for (auto it = customColors.begin(); it != customColors.end(); ++it) {
        if (lowerName.contains(it.key())) {
            return it.value();
        }
    }

    static const QStringList palette = {
        QStringLiteral("#2980b9"), QStringLiteral("#27ae60"), QStringLiteral("#d35400"),
        QStringLiteral("#16a085"), QStringLiteral("#c0392b"), QStringLiteral("#2c3e50"),
        QStringLiteral("#f39c12")
    };
    const QByteArray hash = QCryptographicHash::hash(calName.toUtf8(), QCryptographicHash::Md5);
    const quint32 idx = static_cast<quint8>(hash[0]) % palette.size();
    return palette.at(idx);
}

QString KCardCalPlugin::resolveEventColor(const KCalendarCore::Event::Ptr &ev, const QString &calColor, const QMap<QString, QString> &keywordColors) const
{
    if (!ev->color().isEmpty()) {
        return ev->color();
    }
    const QString rawColor = ev->nonKDECustomProperty("COLOR").trimmed();
    if (rawColor.startsWith(QLatin1Char('#')) && rawColor.size() >= 7) {
        return rawColor.left(7);
    }
    const QString sumLow = ev->summary().toLower();
    for (auto it = keywordColors.begin(); it != keywordColors.end(); ++it) {
        if (!it.key().isEmpty() && sumLow.contains(it.key())) {
            return it.value();
        }
    }
    return calColor;
}

void KCardCalPlugin::refreshWatchPaths()
{
    const QString baseDir = resolveCalendarsDir();
    if (!QDir(baseDir).exists()) {
        return;
    }
    if (!m_watcher.directories().contains(baseDir)) {
        m_watcher.addPath(baseDir);
    }
    const auto subDirs = QDir(baseDir).entryList(QDir::Dirs | QDir::NoDotAndDotDot);
    for (const QString &sub : subDirs) {
        const QString fullPath = baseDir + QLatin1Char('/') + sub;
        if (!m_watcher.directories().contains(fullPath)) {
            m_watcher.addPath(fullPath);
        }
    }
}

void KCardCalPlugin::loadEventsForDateRange(const QDate &startDate, const QDate &endDate)
{
    m_lastStart = startDate;
    m_lastEnd = endDate;

    QMultiHash<QDate, CalendarEvents::EventData> result;
    const QString baseDir = resolveCalendarsDir();
    if (!QDir(baseDir).exists()) {
        Q_EMIT dataReady(result);
        return;
    }

    const auto customColors = loadColorMap(QStringLiteral("calendar_colors"));
    const auto keywordColors = loadColorMap(QStringLiteral("event_keyword_colors"));
    const QTimeZone tz = QTimeZone::systemTimeZone();
    const QDateTime rangeStart(startDate, QTime(0, 0, 0), tz);
    const QDateTime rangeEnd(endDate, QTime(23, 59, 59), tz);

    const auto calDirs = QDir(baseDir).entryList(QDir::Dirs | QDir::NoDotAndDotDot);
    for (const QString &dirName : calDirs) {
        const QString calPath = baseDir + QLatin1Char('/') + dirName;
        QString calName = dirName;
        QFile dnFile(calPath + QStringLiteral("/displayname"));
        if (dnFile.open(QIODevice::ReadOnly)) {
            const QString dn = QString::fromUtf8(dnFile.readAll()).trimmed();
            if (!dn.isEmpty()) {
                calName = dn;
            }
        }
        const QString calColor = resolveCalendarColor(calPath, dirName, calName, customColors);

        KCalendarCore::MemoryCalendar::Ptr calendar(new KCalendarCore::MemoryCalendar(tz));
        KCalendarCore::ICalFormat format;

        QDirIterator it(calPath, {QStringLiteral("*.ics")}, QDir::Files);
        while (it.hasNext()) {
            format.load(calendar, it.next());
        }

        const auto events = calendar->events(startDate, endDate, tz, false);
        for (const auto &ev : events) {
            QList<QDateTime> times;
            if (ev->recurs()) {
                times = ev->recurrence()->timesInInterval(rangeStart, rangeEnd);
            } else {
                times.append(ev->dtStart().toTimeZone(tz));
            }

            const qint64 durationSecs = ev->dtStart().secsTo(ev->dtEnd());
            const QString evColor = resolveEventColor(ev, calColor, keywordColors);

            for (const QDateTime &instStart : times) {
                const QDateTime localStart = instStart.toTimeZone(tz);
                const QDateTime localEnd = localStart.addSecs(durationSecs);
                const QString dateIso = localStart.date().toString(Qt::ISODate);

                CalendarEvents::EventData data;
                data.setTitle(ev->summary());
                data.setDescription(ev->description());
                data.setLocation(ev->location());
                data.setEventType(CalendarEvents::EventData::Event);
                data.setIsAllDay(ev->allDay());
                data.setEventColor(evColor);
                data.setStartDateTime(localStart);
                data.setEndDateTime(localEnd);
                data.setUid(QStringLiteral("kcardcal|%1|%2").arg(dateIso, ev->uid()));

                QDate d = localStart.date();
                const QDate endD = ev->allDay() ? localEnd.date().addDays(-1) : localEnd.date();
                const QDate finalEnd = (endD < d) ? d : endD;

                while (d <= finalEnd) {
                    if (d >= startDate && d <= endDate) {
                        result.insert(d, data);
                    }
                    d = d.addDays(1);
                }
            }
        }
    }

    Q_EMIT dataReady(result);
}
