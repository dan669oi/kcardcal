#pragma once

#include <CalendarEvents/CalendarEventsPlugin>
#include <KCalendarCore/Event>
#include <QFileSystemWatcher>
#include <QDate>
#include <QMap>

class KCardCalPlugin : public CalendarEvents::CalendarEventsPlugin,
                       public CalendarEvents::ShowEventInterface
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID "org.kde.CalendarEventsPlugin" FILE "kcardcal_events.json")
    Q_INTERFACES(CalendarEvents::CalendarEventsPlugin CalendarEvents::ShowEventInterface)

public:
    explicit KCardCalPlugin(QObject *parent = nullptr);
    void loadEventsForDateRange(const QDate &startDate, const QDate &endDate) override;
    bool showEvent(const QString &uid) override;

private:
    QString resolveCalendarsDir() const;
    QMap<QString, QString> loadColorMap(const QString &sectionKey) const;
    QString resolveCalendarColor(const QString &calDirPath, const QString &calId, const QString &calName, const QMap<QString, QString> &customColors) const;
    QString resolveEventColor(const KCalendarCore::Event::Ptr &ev, const QString &calColor, const QMap<QString, QString> &keywordColors) const;
    void refreshWatchPaths();

    QFileSystemWatcher m_watcher;
    QDate m_lastStart;
    QDate m_lastEnd;
};
