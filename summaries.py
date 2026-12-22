"""Short editorial timelines for common topics during source outages."""

TOPICS = {
    "Artificial Intelligence": ("IBM", "https://www.ibm.com/think/topics/history-of-artificial-intelligence", [
        ("1956", "The Dartmouth workshop brought researchers together to study artificial intelligence."),
        ("1997", "IBM's Deep Blue defeated world chess champion Garry Kasparov in a match."),
        ("2012", "AlexNet demonstrated the effectiveness of deep neural networks in image classification.")]),
    "History of the Internet": ("Internet Society", "https://www.internetsociety.org/internet/history-internet/brief-history-internet/", [
        ("1962", "J. C. R. Licklider described a network through which people could share programs and data."),
        ("1969", "UCLA connected the first host computer to ARPANET."),
        ("1983", "ARPANET switched its host communications to TCP/IP.")]),
    "Indian Space Research": ("ISRO", "https://www.isro.gov.in/media_isro/pdf/AnnualReport/Annual_Report_2024_25_Eng.pdf#page=185", [
        ("1962", "India established the Indian National Committee for Space Research."),
        ("1975", "India launched its first satellite, Aryabhata."),
        ("1979", "Bhaskara-I began an experimental Earth observation mission.")]),
    "Industrial Revolution": ("Ohio State University", "https://hti.osu.edu/sites/hti.osu.edu/files/A-Brief-History-of-the-Cotton-Industry-Saburchill-web-site.pdf", [
        ("1769", "Richard Arkwright patented the water frame for spinning yarn."),
        ("1779", "Samuel Crompton developed the spinning mule."),
        ("1785", "Edmund Cartwright patented a power loom for mechanical weaving.")]),
    "History of Robotics": ("International Federation of Robotics", "https://ifr.org/robot-history", [
        ("1961", "General Motors installed a Unimate industrial robot in a manufacturing plant."),
        ("1969", "Kawasaki produced the Kawasaki-Unimate 2000, Japan's first domestically manufactured industrial robot.")]),
    "Apollo 11": ("NASA", "https://www.nasa.gov/mission/apollo-11/", [
        ("1969", "Neil Armstrong and Buzz Aldrin landed on the Moon while Michael Collins remained in lunar orbit.")]),
}


def summaries(topic):
    for title, (source, url, entries) in TOPICS.items():
        if topic.casefold() == title.casefold():
            return [dict(title=title, date=year, description=text, source=source,
                         url=url, citations=[dict(source=source, url=url)])
                    for year, text in entries]
    return []
