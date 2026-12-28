#pragma once

#include <CalendarEvents/CalendarEventsPlugin>
#include <QFileSystemWatcher>
#include <QDate>
#include <QMap>

class KCardCalPlugin : public CalendarEvents::CalendarEventsPlugin
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID "org.kde.CalendarEventsPlugin" FILE "kcardcal_events.json")
    Q_INTERFACES(CalendarEvents::CalendarEventsPlugin)

public:
    explicit KCardCalPlugin(QObject *parent = nullptr);
    void loadEventsForDateRange(const QDate &startDate, const QDate &endDate) override;

private:
    QString resolveCalendarsDir() const;
    QMap<QString, QString> loadCustomColors() const;
    QString resolveCalendarColor(const QString &calDirPath, const QString &calName, const QMap<QString, QString> &customColors) const;
    void refreshWatchPaths();

    QFileSystemWatcher m_watcher;
    QDate m_lastStart;
    QDate m_lastEnd;
};
